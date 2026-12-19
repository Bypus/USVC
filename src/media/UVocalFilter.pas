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

unit UVocalFilter;

{
  Live vocal removal for songs without an instrumental (#INSTRUMENTAL) track.

  Lead vocals are almost always mixed in the centre of the stereo image, so
  the centre signal (L+R)/2 is subtracted from both channels. Only the vocal
  frequency band is removed: the centre bass (kick, bass guitar) and the
  centre highs (cymbals) are kept, which sounds much less hollow than a plain
  L-R cancellation: the whole centre is removed, then its lows and highs,
  split with Linkwitz-Riley filters, are added back. Mono songs cannot be
  processed and are left untouched.
}

interface

{$IFDEF FPC}
  {$MODE Delphi}
{$ENDIF}

{$I switches.inc}

type
  TBiquad = record
    B0, B1, B2, A1, A2: double;
    X1, X2, Y1, Y2: double;
  end;

  TVocalFilter = class
    private
      fSampleRate: double;
      // Linkwitz-Riley (two Butterworth stages) low part and high part
      fLow1, fLow2, fHigh1, fHigh2: TBiquad;
      fAmount: double;        // currently applied amount (smoothed)
      fTargetAmount: single;  // 0 = no change, 1 = vocals removed
      procedure Setup(SampleRate: double);
      function VocalBand(Center: double): double; inline;
    public
      constructor Create;
      // interleaved stereo samples, 16 bit signed (IsFloat = false) or float
      procedure Process(Buffer: Pointer; Size: integer; Channels: integer;
                        SampleRate: double; IsFloat: boolean);
      // set from the vocals volume: 1 - share of the vocals
      property Amount: single read fTargetAmount write fTargetAmount;
  end;

implementation

uses
  Math;

const
  // band of the lead vocals that is removed from the centre
  VOCAL_LOW_HZ = 130;
  VOCAL_HIGH_HZ = 7000;

procedure InitBiquad(var F: TBiquad; HighPass: boolean; Freq, SampleRate: double);
var
  W, Alpha, CosW, A0: double;
begin
  // RBJ cookbook, Butterworth (Q = 1/sqrt(2))
  W := 2 * Pi * Freq / SampleRate;
  CosW := Cos(W);
  Alpha := Sin(W) / Sqrt(2);
  A0 := 1 + Alpha;
  if HighPass then
  begin
    F.B0 := (1 + CosW) / 2 / A0;
    F.B1 := -(1 + CosW) / A0;
  end
  else
  begin
    F.B0 := (1 - CosW) / 2 / A0;
    F.B1 := (1 - CosW) / A0;
  end;
  F.B2 := F.B0;
  F.A1 := -2 * CosW / A0;
  F.A2 := (1 - Alpha) / A0;
  F.X1 := 0; F.X2 := 0; F.Y1 := 0; F.Y2 := 0;
end;

function RunBiquad(var F: TBiquad; X: double): double; inline;
begin
  Result := F.B0 * X + F.B1 * F.X1 + F.B2 * F.X2 - F.A1 * F.Y1 - F.A2 * F.Y2;
  F.X2 := F.X1; F.X1 := X;
  F.Y2 := F.Y1; F.Y1 := Result;
end;

constructor TVocalFilter.Create;
begin
  inherited;
  fSampleRate := 0;
  fAmount := 0;
  fTargetAmount := 0;
end;

procedure TVocalFilter.Setup(SampleRate: double);
begin
  fSampleRate := SampleRate;
  InitBiquad(fLow1, false, VOCAL_LOW_HZ, SampleRate);
  InitBiquad(fLow2, false, VOCAL_LOW_HZ, SampleRate);
  InitBiquad(fHigh1, true, Min(VOCAL_HIGH_HZ, SampleRate * 0.45), SampleRate);
  InitBiquad(fHigh2, true, Min(VOCAL_HIGH_HZ, SampleRate * 0.45), SampleRate);
end;

function TVocalFilter.VocalBand(Center: double): double;
begin
  // the centre without its lows and highs
  Result := Center - RunBiquad(fLow2, RunBiquad(fLow1, Center))
                   - RunBiquad(fHigh2, RunBiquad(fHigh1, Center));
end;

procedure TVocalFilter.Process(Buffer: Pointer; Size: integer; Channels: integer;
  SampleRate: double; IsFloat: boolean);
var
  Frames, I: integer;
  Target, Step, L, R, V: double;
  S16: PSmallInt;
  F32: PSingle;
begin
  if (Channels <> 2) or (Size <= 0) or (SampleRate <= 0) then
    Exit;
  if (SampleRate <> fSampleRate) then
    Setup(SampleRate);

  Target := fTargetAmount;
  // nothing to do (and keep the filter state quiet)
  if (Target <= 0) and (fAmount <= 0) then
    Exit;

  if IsFloat then
    Frames := Size div (2 * SizeOf(single))
  else
    Frames := Size div (2 * SizeOf(SmallInt));
  if (Frames = 0) then
    Exit;
  // glide to the new amount over this buffer, so changes don't click
  Step := (Target - fAmount) / Frames;

  if IsFloat then
  begin
    F32 := Buffer;
    for I := 0 to Frames - 1 do
    begin
      fAmount := fAmount + Step;
      L := F32^;
      R := PSingle(PtrUInt(F32) + SizeOf(single))^;
      V := fAmount * VocalBand((L + R) * 0.5);
      F32^ := L - V;
      PSingle(PtrUInt(F32) + SizeOf(single))^ := R - V;
      Inc(F32, 2);
    end;
  end
  else
  begin
    S16 := Buffer;
    for I := 0 to Frames - 1 do
    begin
      fAmount := fAmount + Step;
      L := S16^;
      R := PSmallInt(PtrUInt(S16) + SizeOf(SmallInt))^;
      V := fAmount * VocalBand((L + R) * 0.5);
      S16^ := EnsureRange(Round(L - V), -32768, 32767);
      PSmallInt(PtrUInt(S16) + SizeOf(SmallInt))^ := EnsureRange(Round(R - V), -32768, 32767);
      Inc(S16, 2);
    end;
  end;
  fAmount := Target;
end;

end.
