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
 * $URL: https://ultrastardx.svn.sourceforge.net/svnroot/ultrastardx/trunk/src/screens/UScreenOptionsGraphics.pas $
 * $Id: UScreenOptionsGraphics.pas 2338 2010-05-03 21:58:30Z k-m_schindler $
 *}

unit UScreenOptionsGraphics;

interface

{$IFDEF FPC}
  {$MODE Delphi}
{$ENDIF}

{$I switches.inc}

uses
  UDisplay,
  UFiles,
  UIni,
  UMenu,
  UMusic,
  UThemes,
  sdl2;

type
  TScreenOptionsGraphics = class(TOptionsMenu)
    private
      SelectWindowMode:    cardinal;
      SelectResolution:    cardinal;

      IResolutionEmpty:    array of UTF8String;
      ResolutionEmpty:     integer; // not used, only to prevent changing original by-ref passed variable

      OldWindowMode:       integer;
      OldAspectRatio:      integer;

      // resolutions shown in the resolution slide: only those matching the
      // selected aspect ratio. ResolutionMap maps them to indices in
      // IResolution / IResolutionFullScreen.
      ResolutionChoices:   array of UTF8String;
      ResolutionMap:       array of integer;
      ResolutionChoice:    integer;

      procedure UpdateWindowMode;
      procedure UpdateResolution(PickMatching: boolean = false);
      procedure ApplyResolutionChoice;
      procedure ApplyAndLeave;

    public
      constructor Create; override;
      function ParseInput(PressedKey: cardinal; CharCode: UCS4Char; PressedDown: boolean): boolean; override;
      procedure OnShow; override;
      procedure OnHide; override;
      procedure OnWindowResized; override;

    protected
      procedure LoadWidgets; override;
  end;

const
  ID='ID_072';   //for help system

implementation

uses
  Math,
  UCommon,
  UConfig,
  UGraphic,
  URecord,
  UHelp,
  ULanguage,
  ULog,
  UUnicodeUtils,
  SysUtils;

type
  InteractionID = (
    iFullscreenSlide,
    iResolutionSlide,
    iAspectRatioSlide,
    iDepthSlide,
    iVisualizerSlide,
    iOscilloscopeSlide,
    iMoveSizeSlide,
    iBackButton
  );

function TScreenOptionsGraphics.ParseInput(PressedKey: cardinal; CharCode: UCS4Char; PressedDown: boolean): boolean;
begin
  Result := true;
  if (PressedDown) then
  begin // Key Down
    // check normal keys
    case PressedKey of
      SDLK_Q:
        begin
          Result := false;
          Exit;
        end;
    end;
    
    // check special keys
    case PressedKey of
      SDLK_ESCAPE,
      SDLK_BACKSPACE :
        begin
          ApplyAndLeave;
          Exit;
        end;
      SDLK_TAB:
      begin
        ScreenPopupHelp.ShowPopup();
      end;
      SDLK_RETURN:
        begin
          if SelInteraction = ord(iBackButton) then
          begin
            ApplyAndLeave;
            Exit;
          end;
        end;
      SDLK_DOWN:
        InteractNext;
      SDLK_UP :
        InteractPrev;
      SDLK_RIGHT:
        begin
          if Interactions[SelInteraction].Typ = iSelectS then
          begin
            AudioPlayback.PlaySound(SoundLib.Option);
            InteractInc;
          end;

          if (Interaction = SelectWindowMode) or (SelInteraction = ord(iAspectRatioSlide)) then
            UpdateResolution(true) // propose a resolution matching the aspect ratio
          else if (SelInteraction = ord(iResolutionSlide)) then
            ApplyResolutionChoice;

        end;
      SDLK_LEFT:
        begin
          if Interactions[SelInteraction].Typ = iSelectS then
          begin
            AudioPlayback.PlaySound(SoundLib.Option);
            InteractDec;
          end;

          if (Interaction = SelectWindowMode) or (SelInteraction = ord(iAspectRatioSlide)) then
            UpdateResolution(true) // propose a resolution matching the aspect ratio
          else if (SelInteraction = ord(iResolutionSlide)) then
            ApplyResolutionChoice;
        end;
    end;
  end;
end;

constructor TScreenOptionsGraphics.Create;
begin
  inherited Create;
  ResolutionEmpty := 0;
  SetLength(IResolutionEmpty, 1);
  IResolutionEmpty[0] := '---';
  Description := Language.Translate('SING_OPTIONS_GRAPHICS_DESC');
  WhereAmI := Language.Translate('SING_OPTIONS_GRAPHICS_WHEREAMI');
  Load;
end;

procedure TScreenOptionsGraphics.OnShow;
begin
  inherited;

  if CurrentWindowMode = Mode_Windowed then Ini.SetResolution(ScreenW, ScreenH);

  OldAspectRatio := Ini.AspectRatio;
  UpdateWindowMode();
  UpdateResolution();

  Interaction := 0;

  if not Help.SetHelpID(ID) then
    Log.LogWarn('No Entry for Help-ID ' + ID, 'ScreenOptionsGraphics');
end;

procedure TScreenOptionsGraphics.OnHide;
begin
  inherited;
  Ini.ClearCustomResolutions();
  // apply a changed aspect ratio (recomputes the visible area and projection)
  CalculateScreenMetrics;
end;

procedure TScreenOptionsGraphics.OnWindowResized;
begin
  inherited;

  UpdateWindowMode;

  if CurrentWindowMode = Mode_Windowed then Ini.SetResolution(ScreenW, ScreenH);
  UpdateResolution;

end;

procedure TScreenOptionsGraphics.UpdateWindowMode;
begin

  UpdateSelectSlideOptions(SelectWindowMode, IFullScreenTranslated, Ini.FullScreen);
  OldWindowMode := integer(Ini.FullScreen);
end;

function MatchesAspectRatio(const Res: UTF8String; AspectRatio: integer): boolean;
var
  W, H: integer;
  Target: real;
begin
  Result := false;
  if not ParseResolutionString(Res, W, H) or (H <= 0) then
    Exit;
  if AspectRatio = 1 then
    Target := 4 / 3
  else
    Target := 16 / 9;
  Result := Abs(W / H - Target) < 0.02;
end;

{ Fills the resolution slide with the resolutions matching the selected aspect
  ratio. With PickMatching, a current resolution that doesn't match is
  replaced by the largest matching one that isn't bigger than it (so the
  picture isn't stretched); otherwise it's kept in the list as is. }
procedure TScreenOptionsGraphics.UpdateResolution(PickMatching: boolean);
var
  Source: TUTF8StringDynArray;
  Current, I, W, H, CurW, CurH: integer;
  Best, BestArea, Smallest, SmallestArea: integer;
begin
  if Ini.Fullscreen = 2 then
  begin
    // borderless fullscreen always uses the desktop resolution
    SetLength(ResolutionMap, 0);
    UpdateSelectSlideOptions(SelectResolution, IResolutionEmpty, ResolutionEmpty);
    Exit;
  end;

  if Ini.Fullscreen = 1 then
  begin
    Source := IResolutionFullScreen;
    Current := Ini.ResolutionFullscreen;
  end
  else
  begin
    Source := IResolution;
    Current := Ini.Resolution;
  end;

  if PickMatching and InRange(Current, 0, High(Source)) and
     not MatchesAspectRatio(Source[Current], Ini.AspectRatio) and
     ParseResolutionString(Source[Current], CurW, CurH) then
  begin
    Best := -1;
    BestArea := -1;
    Smallest := -1;
    SmallestArea := MaxInt;
    for I := 0 to High(Source) do
      if MatchesAspectRatio(Source[I], Ini.AspectRatio) and ParseResolutionString(Source[I], W, H) then
      begin
        if W * H < SmallestArea then
        begin
          Smallest := I;
          SmallestArea := W * H;
        end;
        // largest matching resolution that fits into the current one
        if (W <= CurW) and (H <= CurH) and (W * H > BestArea) then
        begin
          Best := I;
          BestArea := W * H;
        end;
      end;
    if Best < 0 then
      Best := Smallest;
    if Best >= 0 then
      Current := Best;
  end;

  SetLength(ResolutionChoices, 0);
  SetLength(ResolutionMap, 0);
  ResolutionChoice := 0;
  for I := 0 to High(Source) do
    if (I = Current) or MatchesAspectRatio(Source[I], Ini.AspectRatio) then
    begin
      if I = Current then
        ResolutionChoice := Length(ResolutionMap);
      SetLength(ResolutionChoices, Length(ResolutionChoices) + 1);
      ResolutionChoices[High(ResolutionChoices)] := Source[I];
      SetLength(ResolutionMap, Length(ResolutionMap) + 1);
      ResolutionMap[High(ResolutionMap)] := I;
    end;

  UpdateSelectSlideOptions(SelectResolution, ResolutionChoices, ResolutionChoice);
  ApplyResolutionChoice;
end;

{ Saves and applies the settings, then returns to the options menu. A changed
  aspect ratio reloads the theme (its "@Wide" sections) and all screens, like a
  theme change does. This screen is destroyed by that, so callers must exit
  right after calling this. }
procedure TScreenOptionsGraphics.ApplyAndLeave;
var
  AspectChanged: boolean;
  NewW, NewH: integer;
begin
  Ini.Save;
  AudioPlayback.PlaySound(SoundLib.Back);
  AspectChanged := (Ini.AspectRatio <> OldAspectRatio);

  if OldWindowMode <> Ini.FullScreen then UGraphic.UpdateVideoMode()
  else UGraphic.UpdateResolution();

  if AspectChanged then
  begin
    CalculateScreenMetrics;
    Theme.LoadTheme(Ini.Theme, Ini.Color);
    UGraphic.UnLoadScreens();
    UGraphic.LoadScreens(USDXVersionStr);
    Ini.Load;
    AudioInputProcessor.UpdateInputDeviceConfig();
    ScreenOptions.Interaction := 1; // graphics button

    // LoadScreens drains the SDL event queue, including the resize event of
    // the new resolution: sync the metrics with the actual window size
    SDL_GetWindowSize(Screen, @NewW, @NewH);
    UGraphic.OnWindowResized(NewW, NewH);
  end;

  FadeTo(@ScreenOptions);
end;

// stores the resolution picked in the slide into the ini settings
procedure TScreenOptionsGraphics.ApplyResolutionChoice;
begin
  if not InRange(ResolutionChoice, 0, High(ResolutionMap)) then
    Exit;
  if Ini.Fullscreen = 1 then
    Ini.ResolutionFullscreen := ResolutionMap[ResolutionChoice]
  else if Ini.Fullscreen = 0 then
    Ini.Resolution := ResolutionMap[ResolutionChoice];
end;

procedure TScreenOptionsGraphics.LoadWidgets;
begin
  // when editing this, also update the InteractionID enum declaration
  SelectWindowMode := AddSelectSlide('SING_OPTIONS_GRAPHICS_FULLSCREEN', Ini.Fullscreen, IFullScreenTranslated);
  SelectResolution := AddSelectSlide('SING_OPTIONS_GRAPHICS_RESOLUTION', Ini.Resolution, IResolution);
  AddSelectSlide('SING_OPTIONS_GRAPHICS_ASPECT_RATIO', Ini.AspectRatio, IAspectRatio);
  AddSelectSlide('SING_OPTIONS_GRAPHICS_DEPTH', Ini.Depth, IDepth);
  AddSelectSlide('SING_OPTIONS_GRAPHICS_VISUALIZER', Ini.VisualizerOption, IVisualizerTranslated);
  AddSelectSlide('SING_OPTIONS_GRAPHICS_OSCILLOSCOPE', Ini.Oscilloscope, IOscilloscopeTranslated);
  AddSelectSlide('SING_OPTIONS_GRAPHICS_MOVIE_SIZE', Ini.MovieSize, IMovieSizeTranslated);
end;

end.
