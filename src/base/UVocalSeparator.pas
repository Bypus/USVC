{* UltraStar Deluxe - Karaoke Game
 *
 * UltraStar Deluxe is the legal property of its developers, whose names
 * are too numerous to list here. Please refer to the COPYRIGHT
 * file distributed with this source distribution.
 *
 * This program is free software; you can redistribute it and/or
 * modify it under the terms of the GNU General Public License
 * as published by the Free Software Foundation; either version 2
 * of the License, or (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; see the file COPYING. If not, write to
 * the Free Software Foundation, Inc., 51 Franklin Street, Fifth Floor,
 * Boston, MA 02110-1301, USA.
 *
 *}

unit UVocalSeparator;

{
  Optional AI instrumentals (Options > Sound > AI vocal removal): when a song
  without an instrumental track is previewed in the song list and the vocals
  volume is below 100 %, its folder is sent to the AI worker
  (resources/vocal-separator/vocal_separator.py --serve), which makes an
  instrumental in <user folder>/instrumentals with the Mel-Band RoFormer (NVIDIA
  GPU) or Demucs. The next time the song is sung, TSong.InstrumentalFile finds
  it. The songs whose instrumental was made here are sent too: the worker makes
  again the Demucs ones once the RoFormer is available.

  The worker is started once and keeps the AI model loaded; it handles the
  most recent request first and keeps the folder under MAX_GB, deleting the
  instrumentals sung the longest time ago (TouchInstrumental marks a use).
  The worker sends its progress on its standard output, which the song list
  shows as a thin line (VocalSeparatorProgress).
  If Python or Demucs is missing, it is turned off for the session and the
  live vocal filter is used.
}

interface

{$IFDEF FPC}
  {$MODE Delphi}
{$ENDIF}

{$I switches.inc}

uses
  UPath,
  USong;

// asks for the instrumental of a song (ignored if not needed)
procedure RequestInstrumental(Song: TSong);
type
  // the progress line of the song list, animated by UpdateVocalSeparator
  TVocalSeparatorProgress = record
    Alpha:   real;     // 0: nothing to show
    Done:    real;     // part of the current song that is done, 0 to 1
    Loading: boolean;  // the AI model is being loaded (or downloaded)
  end;

// checks the worker and reads its progress (call once per frame)
procedure UpdateVocalSeparator;
function VocalSeparatorProgress: TVocalSeparatorProgress;
// marks an instrumental as just used, for the size limit
procedure TouchInstrumental(const FileName: IPath);

implementation

uses
  Classes,
  Math,
  SysUtils,
  Process,
  sdl2,
  UIni,
  ULog,
  UPathUtils,
  UPlatform;

const
  // exit code of vocal_separator.py when Demucs is not installed
  EXIT_NO_DEMUCS = 3;
  // size limit of the instrumentals folder
  MAX_GB = '5';
  // the worker is not restarted more often than that
  MAX_STARTS = 3;
  // progress bytes of vocal_separator.py, besides 0 to 100 (%)
  PROGRESS_IDLE = 101;
  PROGRESS_LOADING = 102;

var
  Worker: TProcess = nil;
  Sent: TStringList = nil;
  Starts: integer = 0;
  Disabled: boolean = false;
  Progress: TVocalSeparatorProgress = (Alpha: 0; Done: 0; Loading: false);
  ProgressTarget: real = 0;
  ProgressActive: boolean = false;
  ProgressTick: cardinal = 0;

function PythonCommand: UTF8String;
begin
  {$IFDEF MSWINDOWS}
  // the py launcher avoids the Microsoft Store "python" alias
  Result := ExeSearch('py.exe', GetEnvironmentVariable('PATH'));
  if (Result = '') then
    Result := ExeSearch('python.exe', GetEnvironmentVariable('PATH'));
  {$ELSE}
  Result := ExeSearch('python3', GetEnvironmentVariable('PATH'));
  {$ENDIF}
end;

function ScriptPath: IPath;
begin
  Result := ResourcesPath.Append('vocal-separator', pdAppend).Append('vocal_separator.py');
end;

// an instrumental made by the worker, not a song's own #INSTRUMENTAL file
function IsGenerated(const FileName: IPath): boolean;
begin
  Result := FileName.IsChildOf(Platform.GetGameUserPath.Append('instrumentals'), false);
end;

procedure Disable(const Reason: string);
begin
  Log.LogInfo(Reason + ', AI vocal removal is off for this session', 'UVocalSeparator');
  Disabled := true;
end;

function StartWorker: boolean;
var
  Python: UTF8String;
  I: integer;
begin
  Result := false;
  Python := PythonCommand;
  if (Python = '') or (not ScriptPath.IsFile) then
  begin
    Disable('Python or the vocal separator script was not found');
    Exit;
  end;
  Inc(Starts);

  Worker := TProcess.Create(nil);
  Worker.Executable := Python;
  // the py launcher would follow the script's "#!/usr/bin/env python3" line
  // to the Microsoft Store alias; -3 makes it use the installed Python 3
  if SameText(ExtractFileName(Python), 'py.exe') then
    Worker.Parameters.Add('-3');
  Worker.Parameters.Add(ScriptPath.ToNative);
  Worker.Parameters.Add('--serve');
  Worker.Parameters.Add('--max-gb');
  Worker.Parameters.Add(MAX_GB);
  Worker.Parameters.Add('--game');
  // no trailing delimiter: a trailing \ would escape the closing quote on Windows
  Worker.Parameters.Add(ExcludeTrailingPathDelimiter(Platform.GetGameUserPath.ToNative));
  // the worker writes its messages to instrumentals/separator.log
  Worker.Options := [poNoConsole, poUsePipes];
  // an active virtual environment (game started from a terminal) would hide
  // the Python that has Demucs installed
  for I := 1 to GetEnvironmentVariableCount do
    if (Pos('VIRTUAL_ENV=', UpperCase(GetEnvironmentString(I))) <> 1) then
      Worker.Environment.Add(GetEnvironmentString(I));
  try
    Worker.Execute;
    Log.LogStatus('AI vocal removal started', 'UVocalSeparator');
    Result := true;
  except
    on E: Exception do
    begin
      FreeAndNil(Worker);
      Disable('Could not start the vocal separator: ' + E.Message);
    end;
  end;
end;

// reads what the worker has sent, without waiting for more
procedure ReadProgress;
var
  Buffer: array[0..63] of byte;
  Count, I: integer;
begin
  while (Worker.Output.NumBytesAvailable > 0) do
  begin
    Count := Worker.Output.Read(Buffer, Min(SizeOf(Buffer), Worker.Output.NumBytesAvailable));
    if (Count <= 0) then
      Exit;
    for I := 0 to Count - 1 do
      case Buffer[I] of
        0..100:
        begin
          ProgressTarget := Buffer[I] / 100;
          // next song
          if (ProgressTarget < Progress.Done) then
            Progress.Done := ProgressTarget;
          Progress.Loading := false;
          ProgressActive := true;
        end;
        PROGRESS_LOADING:
        begin
          ProgressTarget := 0;
          Progress.Done := 0;
          Progress.Loading := true;
          ProgressActive := true;
        end;
        PROGRESS_IDLE:
          ProgressActive := false;
      end;
  end;
end;

// the worker sends a few steps per second at most: glide between them
procedure AnimateProgress;
var
  Tick: cardinal;
  Elapsed: real;
begin
  Tick := SDL_GetTicks;
  Elapsed := Min(Tick - ProgressTick, 100) / 1000;
  ProgressTick := Tick;
  Progress.Done := Progress.Done + (ProgressTarget - Progress.Done) * Min(1, Elapsed * 5);
  if ProgressActive then
    Progress.Alpha := Min(1, Progress.Alpha + Elapsed * 3)
  else
    // slower, so that the full line is seen
    Progress.Alpha := Max(0, Progress.Alpha - Elapsed);
end;

function VocalSeparatorProgress: TVocalSeparatorProgress;
begin
  Result := Progress;
end;

procedure UpdateVocalSeparator;
begin
  if assigned(Worker) then
    ReadProgress;
  AnimateProgress;
  if (not assigned(Worker)) or Worker.Running then
    Exit;
  ProgressActive := false;
  if (Worker.ExitCode = EXIT_NO_DEMUCS) then
    Disable('Demucs is not installed (pip install demucs)')
  else if (Starts >= MAX_STARTS) then
    Disable('The vocal separator stopped (see instrumentals/separator.log)');
  FreeAndNil(Worker);
  // requests the dead worker had not done can be sent again
  Sent.Clear;
end;

procedure RequestInstrumental(Song: TSong);
var
  Line: UTF8String;
  Instrumental: IPath;
begin
  if Disabled or (Ini.AIVocalRemoval = 0) or (not assigned(Song)) or Song.Main then
    Exit;
  // the vocals are wanted: nothing to make
  if (Ini.VocalsVolume >= 100) then
    Exit;
  // the worker knows which model made a generated instrumental, and skips it
  // if it is already the best one
  Instrumental := Song.InstrumentalFile;
  if (Instrumental <> PATH_NONE) and (not IsGenerated(Instrumental)) then
    Exit;

  UpdateVocalSeparator;
  Line := ExcludeTrailingPathDelimiter(Song.Path.ToUTF8);
  if (Sent.IndexOf(Line) >= 0) then
    Exit;
  if (not assigned(Worker)) and ((Disabled) or (not StartWorker)) then
    Exit;
  Line := Line + #10;
  try
    Worker.Input.WriteBuffer(Line[1], Length(Line));
    Sent.Add(ExcludeTrailingPathDelimiter(Song.Path.ToUTF8));
  except
    on E: Exception do
      Log.LogWarn('Could not send a song to the vocal separator: ' + E.Message, 'UVocalSeparator');
  end;
end;

procedure TouchInstrumental(const FileName: IPath);
begin
  // only the instrumentals made here (not the songs' own #INSTRUMENTAL files)
  if not IsGenerated(FileName) then
    Exit;
  FileSetDate(FileName.ToNative, DateTimeToFileDate(Now));
end;

initialization
  Sent := TStringList.Create;
  Sent.CaseSensitive := false;

finalization
  // closing its input ends the worker after its current song
  if assigned(Worker) then
  begin
    try
      Worker.CloseInput;
    except
    end;
    Worker.Free;
  end;
  Sent.Free;
end.
