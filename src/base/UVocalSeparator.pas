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
  On-demand AI instrumentals: when a song without an instrumental track is
  previewed in the song list (and the vocals volume is below 100 %), the
  Demucs tool (resources/vocal-separator/usvc_separate.py) is started in the
  background to make one in <user folder>/instrumentals. The next time the
  song is sung, TSong.InstrumentalFile finds it. One song at a time; the last
  requested song waits for the current one. If Python or Demucs is missing,
  it is turned off for the session and the live vocal filter is used.
}

interface

{$IFDEF FPC}
  {$MODE Delphi}
{$ENDIF}

{$I switches.inc}

uses
  USong;

// asks for the instrumental of a song (ignored if not needed)
procedure RequestInstrumental(Song: TSong);
// starts the waiting request when the running one is done (call regularly)
procedure UpdateVocalSeparator;

implementation

uses
  Classes,
  SysUtils,
  Process,
  UIni,
  ULog,
  UPath,
  UPathUtils,
  UPlatform;

const
  // exit code of usvc_separate.py when Demucs is not installed
  EXIT_NO_DEMUCS = 3;

var
  Running: TProcess = nil;
  RunningFolder: UTF8String = '';
  PendingFolder: UTF8String = '';
  Disabled: boolean = false;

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
  Result := ResourcesPath.Append('vocal-separator', pdAppend).Append('usvc_separate.py');
end;

procedure Start(const Folder: UTF8String);
var
  Python: UTF8String;
  I: integer;
begin
  Python := PythonCommand;
  if (Python = '') or (not ScriptPath.IsFile) then
  begin
    Log.LogInfo('Python or the vocal separator script was not found, AI instrumentals are off',
                'UVocalSeparator');
    Disabled := true;
    Exit;
  end;

  Running := TProcess.Create(nil);
  Running.Executable := Python;
  // the py launcher would follow the script's "#!/usr/bin/env python3" line
  // to the Microsoft Store alias; -3 makes it use the installed Python 3
  if SameText(ExtractFileName(Python), 'py.exe') then
    Running.Parameters.Add('-3');
  Running.Parameters.Add(ScriptPath.ToNative);
  Running.Parameters.Add('--game');
  // no trailing delimiter: a trailing \ would escape the closing quote on Windows
  Running.Parameters.Add(ExcludeTrailingPathDelimiter(Platform.GetGameUserPath.ToNative));
  Running.Parameters.Add(Folder);
  Running.Options := [poNoConsole];
  // an active virtual environment (game started from a terminal) would hide
  // the Python that has Demucs installed
  for I := 1 to GetEnvironmentVariableCount do
    if (Pos('VIRTUAL_ENV=', UpperCase(GetEnvironmentString(I))) <> 1) then
      Running.Environment.Add(GetEnvironmentString(I));
  try
    Running.Execute;
    RunningFolder := Folder;
    Log.LogStatus('Making the instrumental of ' + Folder, 'UVocalSeparator');
  except
    on E: Exception do
    begin
      Log.LogError('Could not start the vocal separator: ' + E.Message, 'UVocalSeparator');
      FreeAndNil(Running);
      Disabled := true;
    end;
  end;
end;

procedure UpdateVocalSeparator;
begin
  if assigned(Running) then
  begin
    if Running.Running then
      Exit;
    if (Running.ExitCode = EXIT_NO_DEMUCS) then
    begin
      Log.LogInfo('Demucs is not installed (pip install demucs), AI instrumentals are off',
                  'UVocalSeparator');
      Disabled := true;
    end
    else if (Running.ExitCode <> 0) then
      Log.LogWarn('The vocal separator failed for ' + RunningFolder, 'UVocalSeparator');
    FreeAndNil(Running);
    RunningFolder := '';
  end;

  if (PendingFolder <> '') and (not Disabled) then
  begin
    Start(PendingFolder);
    PendingFolder := '';
  end;
end;

procedure RequestInstrumental(Song: TSong);
var
  Folder: UTF8String;
begin
  if Disabled or (not assigned(Song)) or Song.Main then
    Exit;
  // the vocals are wanted: nothing to make
  if (Ini.VocalsVolume >= 100) then
    Exit;
  if (Song.InstrumentalFile <> PATH_NONE) then
    Exit;

  Folder := ExcludeTrailingPathDelimiter(Song.Path.ToNative);
  if (Folder = RunningFolder) then
    Exit;
  PendingFolder := Folder;
  UpdateVocalSeparator;
end;

finalization
  // a running separation finishes on its own; don't wait for it
  FreeAndNil(Running);
end.
