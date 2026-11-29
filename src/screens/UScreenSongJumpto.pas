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
 * $URL: svn://basisbit@svn.code.sf.net/p/ultrastardx/svn/trunk/src/screens/UScreenSongJumpto.pas $
 * $Id: UScreenSongJumpto.pas 2199 2010-03-14 20:56:20Z brunzelchen $
 *}

unit UScreenSongJumpto;

interface

{$IFDEF FPC}
  {$MODE Delphi}
{$ENDIF}

{$I switches.inc}

uses
  UDisplay,
  UFiles,
  UMenu,
  UMusic,
  URenderer,
  USongs,
  UThemes,
  sdl2,
  SysUtils;

type
  TScreenSongJumpto = class(TMenu)
    private
      //For ChangeMusic
      fLastPlayed: integer;
      fVisible: boolean;
      fSelectType: TSongFilter;
      fVisSongs: integer;

      // values of the current filter type found in the song library
      // (languages, genres...) with their song counts, shown as a list under
      // the search field and picked with up/down. fValueIdx = -1 is the
      // "All" row (no filter).
      fValues: array of UTF8String;
      fCounts: array of integer;
      fTotalSongs: integer;
      fValueIdx: integer;
      fValueMode: boolean; // the current filter was picked from the list
      fNarrowText: UTF8String; // typed text: only values containing it are listed
      fValuesValid: boolean;   // fValues matches the current type and typed text
      fPanelTex, fRowTex: TTexture;

      procedure SetTextFound(Count: Cardinal);
      function IsValueFilter: boolean;
      procedure CollectValues;
      procedure StepValue(Delta: integer);
      procedure ApplyValue;
      procedure OnTypeChanged;
      procedure DrawValueList;
      function NeedsMoreText: boolean;

      //Visible //Whether the Menu should be Drawn
      //Whether the Menu should be Drawn
      procedure SetVisible(Value: boolean);
    public
      constructor Create; override;
      destructor Destroy; override;

      function ParseInput(PressedKey: cardinal; CharCode: UCS4Char; PressedDown: boolean): boolean; override;
      procedure OnShow; override;
      function Draw: boolean; override;
      procedure ReapplyFilter;

      property Visible: boolean read fVisible write SetVisible;
  end;

const
  ID='ID_016';   //for help system

implementation

uses
  Classes,
  Math,
  UCommon,
  UGraphic,
  UHelp,
  USkins,
  UText,
  UIni,
  ULanguage,
  ULog,
  UMain,
  UParty,
  UScreenSong,
  UUnicodeUtils;

function TScreenSongJumpto.ParseInput(PressedKey: cardinal; CharCode: UCS4Char; PressedDown: boolean): boolean;
begin
  Result := true;
  if (PressedDown) then
  begin // Key Down
    // check normal keys
    if (IsAlphaNumericChar(CharCode) or
        IsPunctuationChar(CharCode)) then
    begin
      if (Interaction = 0) then
      begin
        Button[0].Text[0].ColR := Theme.SongJumpto.ButtonSearchText.ColR;
        Button[0].Text[0].ColG := Theme.SongJumpto.ButtonSearchText.ColG;
        Button[0].Text[0].ColB := Theme.SongJumpto.ButtonSearchText.ColB;

        // after picking a value, typing continues the typed text
        if fValueMode then
          Button[0].Text[0].Text := fNarrowText;
        Button[0].Text[0].Text := Button[0].Text[0].Text + UCS4ToUTF8String(CharCode);
        fNarrowText := Button[0].Text[0].Text;
        fValueIdx := -1;
        fValueMode := false;
        if IsValueFilter then
          CollectValues;
        SetTextFound(CatSongs.SetFilter(Button[0].Text[0].Text, fSelectType));
        ScreenSong.NextRandomSearchIdx := CatSongs.VisibleSongs;
      end;
    end;

    // check special keys
    case PressedKey of
      SDLK_BACKSPACE:
        begin
          if fValueMode then
            Button[0].Text[0].Text := fNarrowText;
          if (Interaction = 0) and (Length(Button[0].Text[0].Text) > 0) then
          begin
            Button[0].Text[0].DeleteLastLetter();
            fNarrowText := Button[0].Text[0].Text;
            fValueIdx := -1;
            fValueMode := false;
            if IsValueFilter then
              CollectValues;
            SetTextFound(CatSongs.SetFilter(Button[0].Text[0].Text, fSelectType));
            ScreenSong.NextRandomSearchIdx := CatSongs.VisibleSongs;
          end;
        end;

      SDLK_TAB:
        begin
          ScreenPopupHelp.ShowPopup();
        end;

      SDLK_RETURN,
      SDLK_ESCAPE:
        begin
          Visible := false;
          AudioPlayback.PlaySound(SoundLib.Back);
          if (fVisSongs = 0) and (Length(Button[0].Text[0].Text) > 0) then
          begin
            //ScreenSong.UnLoadDetailedCover;
            Button[0].Text[0].Text := '';
            CatSongs.SetFilter('', fltAll);
            ScreenSong.NextRandomSearchIdx := CatSongs.VisibleSongs;
            SetTextFound(0);
          end;
        end;

      // browse the values of the library (e.g. every language) for
      // Language/Edition/Genre/Year/Creator searches
      SDLK_DOWN:
        StepValue(1);

      SDLK_UP:
        StepValue(-1);

      SDLK_RIGHT:
        begin
          Interaction := 1;
          InteractInc;
          OnTypeChanged;
          if (Length(Button[0].Text[0].Text) > 0) then
          begin
            SetTextFound(CatSongs.SetFilter(Button[0].Text[0].Text, fSelectType));
            ScreenSong.NextRandomSearchIdx := CatSongs.VisibleSongs;
          end;
          Interaction := 0;
        end;
      SDLK_LEFT:
        begin
          Interaction := 1;
          InteractDec;
          OnTypeChanged;
          if (Length(Button[0].Text[0].Text) > 0) then
          begin
            SetTextFound(CatSongs.SetFilter(Button[0].Text[0].Text, fSelectType));
            ScreenSong.NextRandomSearchIdx := CatSongs.VisibleSongs;
          end;
          Interaction := 0;
        end;
    end;
  end;
end;

constructor TScreenSongJumpto.Create;
var
  ButtonID: integer;
begin
  inherited Create;

  AddText(Theme.SongJumpto.TextFound);

  LoadFromTheme(Theme.SongJumpto);

  ButtonID := AddButton(Theme.SongJumpto.ButtonSearchText);

  if (Length(Button[0].Text) = 0) then
    AddButtonText(14, 20, '');

  Button[ButtonID].Text[0].Writable := true;

  fSelectType := fltAll;
  AddSelectSlide(Theme.SongJumpto.SelectSlideType, PInteger(@fSelectType)^, Theme.SongJumpto.IType);
  fValueIdx := -1;
  fValueMode := false;

  // list of values: dark panel and highlighted row, rounded like the theme
  fPanelTex := Renderer.GetTexture(Skin.GetTextureFileName('interface_dialog_backgroundtop2'), TEXTURE_TYPE_TRANSPARENT);
  fPanelTex.SliceSize := 12;
  fPanelTex.SliceTexPx := 24;
  fRowTex := Renderer.GetTexture(Skin.GetTextureFileName('Button'), TEXTURE_TYPE_TRANSPARENT);
  fRowTex.SliceSize := 6;
  fRowTex.SliceTexPx := 16;

  Interaction := 0;
  fLastPlayed  := 0;
end;

function TScreenSongJumpto.IsValueFilter: boolean;
begin
  Result := fSelectType in [fltArtist, fltLanguage, fltEdition, fltGenre, fltYear, fltCreator];
end;

destructor TScreenSongJumpto.Destroy;
begin
  fPanelTex.Free;
  fRowTex.Free;
  inherited;
end;

// distinct values of the current filter type with their song counts, sorted;
// with a typed text only the values containing it
procedure TScreenSongJumpto.CollectValues;
var
  Values: TStringList;
  I, J, Idx: integer;
  Parts: TFilterValues;
  Narrow: UTF8String;
  Matches: boolean;
begin
  Narrow := UTF8LowerCase(Trim(fNarrowText));
  fValuesValid := true;
  SetLength(fValues, 0);
  SetLength(fCounts, 0);
  fTotalSongs := 0;
  if NeedsMoreText then
  begin
    // too many artists to list them all: wait for 2 typed letters
    for I := 0 to High(CatSongs.Song) do
      if not CatSongs.Song[I].Main then
        Inc(fTotalSongs);
    Exit;
  end;
  Values := TStringList.Create;
  try
    Values.CaseSensitive := false;
    Values.Sorted := true;
    for I := 0 to High(CatSongs.Song) do
    begin
      if CatSongs.Song[I].Main then
        Continue;
      Parts := SplitFilterValues(SongFilterField(CatSongs.Song[I], fSelectType), fSelectType);
      Matches := false;
      for J := 0 to High(Parts) do
      begin
        if (Narrow <> '') and (Pos(Narrow, UTF8LowerCase(Parts[J])) = 0) then
          Continue;
        Matches := true;
        Idx := Values.IndexOf(Parts[J]);
        if (Idx < 0) then
          Values.AddObject(Parts[J], TObject(PtrInt(1)))
        else
          Values.Objects[Idx] := TObject(PtrInt(Values.Objects[Idx]) + 1);
      end;
      if Matches or (Narrow = '') then
        Inc(fTotalSongs);
    end;
    SetLength(fValues, Values.Count);
    SetLength(fCounts, Values.Count);
    for I := 0 to Values.Count - 1 do
    begin
      fValues[I] := Values[I];
      fCounts[I] := integer(PtrInt(Values.Objects[I]));
    end;
  finally
    Values.Free;
  end;
end;

// moves the selection in the value list and filters right away
procedure TScreenSongJumpto.StepValue(Delta: integer);
begin
  if not IsValueFilter then
    Exit;
  if not fValuesValid then
    CollectValues;
  fValueIdx := EnsureRange(fValueIdx + Delta, -1, High(fValues));
  ApplyValue;
end;

// artists are only listed once 2 letters are typed (there are too many)
function TScreenSongJumpto.NeedsMoreText: boolean;
begin
  Result := (fSelectType = fltArtist) and (LengthUTF8(Trim(fNarrowText)) < 2);
end;

procedure TScreenSongJumpto.ApplyValue;
begin
  Button[0].Text[0].ColR := Theme.SongJumpto.ButtonSearchText.ColR;
  Button[0].Text[0].ColG := Theme.SongJumpto.ButtonSearchText.ColG;
  Button[0].Text[0].ColB := Theme.SongJumpto.ButtonSearchText.ColB;

  if (fValueIdx < 0) and (fNarrowText <> '') then
  begin
    // "All" while text is typed: back to the typed search
    fValueMode := false;
    Button[0].Text[0].Text := fNarrowText;
    SetTextFound(CatSongs.SetFilter(fNarrowText, fSelectType));
  end
  else if (fValueIdx < 0) then
  begin
    // "All": no filter
    fValueMode := false;
    Button[0].Text[0].Text := '';
    CatSongs.SetFilter('', fltAll);
    SetTextFound(0);
    Text[0].Text := Language.Translate('SONG_JUMPTO_HELP_VALUES');
  end
  else
  begin
    fValueMode := true;
    Button[0].Text[0].Text := fValues[fValueIdx];
    SetTextFound(CatSongs.SetFilterValue(fValues[fValueIdx], fSelectType));
  end;
  ScreenSong.NextRandomSearchIdx := CatSongs.VisibleSongs;
end;

procedure TScreenSongJumpto.OnTypeChanged;
begin
  // a value picked for the previous type means nothing for the new one
  if fValueMode then
    Button[0].Text[0].Text := fNarrowText;
  fNarrowText := Button[0].Text[0].Text;
  SetLength(fValues, 0);
  SetLength(fCounts, 0);
  fValuesValid := false;
  fValueIdx := -1;
  fValueMode := false;
  if IsValueFilter then
    CollectValues;
  // with an empty field, tell how to pick a value
  if (Length(Button[0].Text[0].Text) = 0) then
  begin
    if IsValueFilter then
      Text[0].Text := Language.Translate('SONG_JUMPTO_HELP_VALUES')
    else
      Text[0].Text := Theme.SongJumpto.NoSongsFound;
  end;
end;

{ List of the values (with song counts) under the search field, for the
  Language/Edition/Genre/Year/Creator searches. }
procedure TScreenSongJumpto.DrawValueList;
const
  PANEL_X = 250;
  PANEL_Y = 164;
  PANEL_W = 300;
  ROW_H = 26;
  MAX_ROWS = 12;
  PAD = 6;
  TEXT_SIZE = 20;
var
  Total, Rows, First, Sel, R, Idx, C: integer;
  RowY, CountW, ThumbH: real;
  Accent, Dim: TRGB;
  LabelText, CountText: UTF8String;
begin
  if not fValuesValid then
    CollectValues;
  Total := Length(fValues) + 1; // + "All"
  if NeedsMoreText then
    Total := 2; // "All" + hint
  Rows := Min(Total, MAX_ROWS);
  Sel := fValueIdx + 1;
  First := EnsureRange(Sel - MAX_ROWS div 2, 0, Max(0, Total - Rows));

  Accent.R := 0.3; Accent.G := 0.6; Accent.B := 1;
  C := ColorExists('ColorDark');
  if (C >= 0) then Accent := UThemes.Color[C].RGB;
  Dim.R := 0.7; Dim.G := 0.72; Dim.B := 0.76;
  C := ColorExists('GrayLight');
  if (C >= 0) then Dim := UThemes.Color[C].RGB;

  fPanelTex.X := PANEL_X;
  fPanelTex.Y := PANEL_Y;
  fPanelTex.Z := 0.965;
  fPanelTex.W := PANEL_W;
  fPanelTex.H := Rows * ROW_H + 2 * PAD;
  fPanelTex.ColR := 1; fPanelTex.ColG := 1; fPanelTex.ColB := 1;
  fPanelTex.Alpha := 1;
  Renderer.DrawTexture(fPanelTex);

  SetFontFamily(0);
  SetFontStyle(ftRegular);
  SetFontItalic(false);
  SetFontReflection(false, 0);
  SetFontSize(TEXT_SIZE);
  SetFontZ(0.98);

  for R := 0 to Rows - 1 do
  begin
    Idx := First + R;
    RowY := PANEL_Y + PAD + R * ROW_H;

    if (Idx = Sel) then
    begin
      fRowTex.X := PANEL_X + PAD;
      fRowTex.Y := RowY;
      fRowTex.Z := 0.97;
      fRowTex.W := PANEL_W - 2 * PAD - 8;
      fRowTex.H := ROW_H;
      fRowTex.ColR := Accent.R; fRowTex.ColG := Accent.G; fRowTex.ColB := Accent.B;
      fRowTex.Alpha := 1;
      Renderer.DrawTexture(fRowTex);
    end;

    if (Idx = 0) then
    begin
      LabelText := Language.Translate('SONG_JUMPTO_ALL_VALUES');
      CountText := IntToStr(fTotalSongs);
    end
    else if NeedsMoreText then
    begin
      SetFontColor(Dim.R, Dim.G, Dim.B, 1);
      SetFontPos(PANEL_X + PAD + 10, RowY + (ROW_H - TEXT_SIZE) / 2 - 1);
      PrintText(Language.Translate('SONG_JUMPTO_TYPE_MORE'));
      Continue;
    end
    else
    begin
      LabelText := fValues[Idx - 1];
      CountText := IntToStr(fCounts[Idx - 1]);
    end;

    SetFontColor(1, 1, 1, 1);
    SetFontPos(PANEL_X + PAD + 10, RowY + (ROW_H - TEXT_SIZE) / 2 - 1);
    PrintText(LabelText);

    CountW := TextWidth(CountText);
    if (Idx = Sel) then
      SetFontColor(1, 1, 1, 1)
    else
      SetFontColor(Dim.R, Dim.G, Dim.B, 1);
    SetFontPos(PANEL_X + PANEL_W - PAD - 18 - CountW, RowY + (ROW_H - TEXT_SIZE) / 2 - 1);
    PrintText(CountText);
  end;

  // scrollbar when the list is longer than the panel
  if (Total > Rows) then
  begin
    ThumbH := Max(12, (Rows * ROW_H) * Rows / Total);
    Renderer.DrawQuad(PANEL_X + PANEL_W - PAD - 4, PANEL_Y + PAD, 0.97, 3, Rows * ROW_H, 1, 1, 1, 0.12);
    Renderer.DrawQuad(PANEL_X + PANEL_W - PAD - 4,
      PANEL_Y + PAD + (Rows * ROW_H - ThumbH) * First / (Total - Rows), 0.975, 3, ThumbH,
      Accent.R, Accent.G, Accent.B, 1);
  end;
end;

procedure TScreenSongJumpto.ReapplyFilter;
begin
  if fValueMode and (Length(Button[0].Text[0].Text) > 0) then
    SetTextFound(CatSongs.SetFilterValue(Button[0].Text[0].Text, fSelectType))
  else if (Length(Button[0].Text[0].Text) > 0) then
    SetTextFound(CatSongs.SetFilter(Button[0].Text[0].Text, fSelectType));
end;

procedure TScreenSongJumpto.SetVisible(Value: boolean);
begin
//If change from invisible to Visible then OnShow
  if (fVisible = false) and (Value = true) then
    OnShow;

  SetTextInput(Value);
  fVisible := Value;
end;

procedure TScreenSongJumpto.OnShow;
begin
  inherited;

  if not Help.SetHelpID(ID) then
    Log.LogWarn('No Entry for Help-ID ' + ID, 'ScreenSongJumpTo');

  //Reset Screen if no Old Search is Displayed
  if (CatSongs.CatNumShow <> -2) then
  begin
    SelectsS[0].SetSelectOpt(0);

    Button[0].Text[0].Text := '';
    Text[0].Text := Theme.SongJumpto.NoSongsFound;
    fNarrowText := '';
    fValueMode := false;
    fValueIdx := -1;
    SetLength(fValues, 0);
    fValuesValid := false;
  end;

  //Select Input
  Interaction := 0;
  Button[0].Text[0].Selected := true;

  fLastPlayed := ScreenSong.Interaction;
end;

function TScreenSongJumpto.Draw: boolean;
begin
  Renderer.ClearFrameBuffer(CLEAR_DEPTH);
  Result := inherited Draw;
  if IsValueFilter then
    DrawValueList;
end;

procedure TScreenSongJumpto.SetTextFound(Count: cardinal);
begin
  if (Count = 0) then
  begin
    Text[0].Text := Theme.SongJumpto.NoSongsFound;
    if (Length(Button[0].Text[0].Text) = 0) then
      ScreenSong.HideCatTL
    else
      ScreenSong.ShowCatTLCustom(Format(Theme.SongJumpto.CatText, [Button[0].Text[0].Text]));
  end
  else
  begin
    Text[0].Text := Format(Theme.SongJumpto.SongsFound, [Count]);

    //Set CatTopLeftText
    ScreenSong.ShowCatTLCustom(Format(Theme.SongJumpto.CatText, [Button[0].Text[0].Text]));
  end;

  //Set visSongs
  fVisSongs := Count;

  //Fix SongSelection
  if (TSongMenuMode(Ini.SongMenu) = smRoulette) then
  begin
    ScreenSong.Interaction := high(CatSongs.Song);
  end;

  if (TSongMenuMode(Ini.SongMenu) in [smChessboard, smList]) then
  begin
    ScreenSong.Interaction := 0;
    ScreenSong.ChessboardMinLine := 0;
    ScreenSong.ListMinLine := 0;
  end;

  ScreenSong.SelectNext;
  ScreenSong.FixSelected;

  ScreenSong.SetScrollRefresh;

  //Play Correct Music
  if (ScreenSong.Interaction <> fLastPlayed) or (CatSongs.VisibleSongs = 0) then
  begin
    if (CatSongs.VisibleSongs > 0) then
      fLastPlayed := ScreenSong.Interaction
    else
      fLastPlayed := -1;

    ScreenSong.ChangeMusic;
  end;
end;

end.
