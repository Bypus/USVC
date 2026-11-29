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
      // (languages, genres...), browsed with up/down
      fValues: array of UTF8String;
      fValueIdx: integer;

      procedure SetTextFound(Count: Cardinal);
      function IsValueFilter: boolean;
      procedure CollectValues;
      procedure StepValue(Delta: integer);
      procedure OnTypeChanged;

      //Visible //Whether the Menu should be Drawn
      //Whether the Menu should be Drawn
      procedure SetVisible(Value: boolean);
    public
      constructor Create; override;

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
  UGraphic,
  UHelp,
  UIni,
  ULanguage,
  ULog,
  UMain,
  UParty,
  URenderer,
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

        Button[0].Text[0].Text := Button[0].Text[0].Text + UCS4ToUTF8String(CharCode);
        fValueIdx := -1;
        SetTextFound(CatSongs.SetFilter(Button[0].Text[0].Text, fSelectType));
        ScreenSong.NextRandomSearchIdx := CatSongs.VisibleSongs;
      end;
    end;

    // check special keys
    case PressedKey of
      SDLK_BACKSPACE:
        begin
          if (Interaction = 0) and (Length(Button[0].Text[0].Text) > 0) then
          begin
            Button[0].Text[0].DeleteLastLetter();
            fValueIdx := -1;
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

  Interaction := 0;
  fLastPlayed  := 0;
end;

function TScreenSongJumpto.IsValueFilter: boolean;
begin
  Result := fSelectType in [fltLanguage, fltEdition, fltGenre, fltYear, fltCreator];
end;

// distinct values of the current filter type, sorted, without duplicates
procedure TScreenSongJumpto.CollectValues;
var
  Values: TStringList;
  I: integer;
  Value: UTF8String;
begin
  SetLength(fValues, 0);
  Values := TStringList.Create;
  try
    Values.CaseSensitive := false;
    Values.Sorted := true;
    Values.Duplicates := dupIgnore;
    for I := 0 to High(CatSongs.Song) do
    begin
      if CatSongs.Song[I].Main then
        Continue;
      case fSelectType of
        fltLanguage: Value := CatSongs.Song[I].Language;
        fltEdition:  Value := CatSongs.Song[I].Edition;
        fltGenre:    Value := CatSongs.Song[I].Genre;
        fltCreator:  Value := CatSongs.Song[I].Creator;
        fltYear:
          if CatSongs.Song[I].Year > 0 then
            Value := IntToStr(CatSongs.Song[I].Year)
          else
            Value := '';
      else
        Value := '';
      end;
      Value := Trim(Value);
      if (Value <> '') then
        Values.Add(Value);
    end;
    SetLength(fValues, Values.Count);
    for I := 0 to Values.Count - 1 do
      fValues[I] := Values[I];
  finally
    Values.Free;
  end;
end;

// puts the next/previous library value into the search field and filters
procedure TScreenSongJumpto.StepValue(Delta: integer);
var
  Count: integer;
begin
  if not IsValueFilter then
    Exit;
  if (Length(fValues) = 0) then
    CollectValues;
  Count := Length(fValues);
  if (Count = 0) then
    Exit;

  if (fValueIdx < 0) then
  begin
    if (Delta > 0) then
      fValueIdx := 0
    else
      fValueIdx := Count - 1;
  end
  else
    fValueIdx := (fValueIdx + Delta + Count) mod Count;

  Button[0].Text[0].ColR := Theme.SongJumpto.ButtonSearchText.ColR;
  Button[0].Text[0].ColG := Theme.SongJumpto.ButtonSearchText.ColG;
  Button[0].Text[0].ColB := Theme.SongJumpto.ButtonSearchText.ColB;
  Button[0].Text[0].Text := fValues[fValueIdx];
  SetTextFound(CatSongs.SetFilter(Button[0].Text[0].Text, fSelectType));
  ScreenSong.NextRandomSearchIdx := CatSongs.VisibleSongs;
end;

procedure TScreenSongJumpto.OnTypeChanged;
begin
  SetLength(fValues, 0);
  fValueIdx := -1;
  // with an empty field, tell how to pick a value
  if (Length(Button[0].Text[0].Text) = 0) then
  begin
    if IsValueFilter then
      Text[0].Text := Language.Translate('SONG_JUMPTO_HELP_VALUES')
    else
      Text[0].Text := Theme.SongJumpto.NoSongsFound;
  end;
end;

procedure TScreenSongJumpto.ReapplyFilter;
begin
  if (Length(Button[0].Text[0].Text) > 0) then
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
