#Requires -Version 7.0
# Windows: pwsh -NoProfile -File .\build-icon.ps1
# Regenerates only the two sibling assets. Keep the vector points and palette
# aligned with crest() and sparkle() in ../src/tavern.rs.
using namespace System.Drawing
using namespace System.Drawing.Drawing2D
using namespace System.Drawing.Imaging
using namespace System.IO

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing.Common

function New-CrestBitmap([int]$Size) {
    $pixels = $Size * 8
    $canvas = [Bitmap]::new($pixels, $pixels)
    $g = [Graphics]::FromImage($canvas)
    $tile = [GraphicsPath]::new()
    $bg = [LinearGradientBrush]::new([RectangleF]::new(0, 0, 44, 44),
        [Color]::FromArgb(43, 15, 30), [Color]::FromArgb(19, 12, 22), 72.0)
    $pink = [SolidBrush]::new([Color]::FromArgb(255, 71, 137))
    $star = [SolidBrush]::new([Color]::FromArgb(255, 244, 231))
    # Maintain a readable stem and star on the taskbar.
    $weight = [Math]::Max(2.25, [Math]::Min(3.55, 57.0 / $Size + 0.35))
    $gold = [Pen]::new([Color]::FromArgb(255, 197, 117), $weight)
    $bitmap = [Bitmap]::new($Size, $Size, [PixelFormat]::Format32bppArgb)
    $out = [Graphics]::FromImage($bitmap)
    try {
        $g.SmoothingMode = [SmoothingMode]::AntiAlias
        $g.ScaleTransform($pixels / 44.0, $pixels / 44.0)
        $tile.AddArc(0, 0, 19, 19, 180, 90)
        $tile.AddArc(25, 0, 19, 19, 270, 90)
        $tile.AddArc(25, 25, 19, 19, 0, 90)
        $tile.AddArc(0, 25, 19, 19, 90, 90)
        $tile.CloseFigure()
        $g.FillPath($bg, $tile)

        $g.TranslateTransform(1, 1.5)
        $g.FillPolygon($pink, [PointF[]]@([PointF]::new(4,11), [PointF]::new(38,11), [PointF]::new(21,28)))
        $gold.LineJoin = [LineJoin]::Round
        $g.DrawLines($gold, [PointF[]]@([PointF]::new(12,6), [PointF]::new(3,6), [PointF]::new(21,26), [PointF]::new(39,6), [PointF]::new(29,6)))
        $g.DrawLine($gold, 21, 26, 21, 39)
        $g.DrawLine($gold, 11, 39, 31, 39)
        $g.TranslateTransform(21, 10)
        $r = 9.0
        $thickness = [Math]::Max(1.0, $weight / 2.25)
        $x = 0.20 * $r * $thickness
        $y = 0.17 * $r * $thickness
        foreach ($i in -1, 1) {
            $g.FillPolygon($star, [PointF[]]@(
                [PointF]::new(-$x, 0), [PointF]::new($x, 0), [PointF]::new(0, $r * $i)))
            $g.FillPolygon($star, [PointF[]]@(
                [PointF]::new(0, -$y), [PointF]::new(0, $y), [PointF]::new($r * $i * 0.76, 0)))
        }

        $out.InterpolationMode = [InterpolationMode]::HighQualityBicubic
        $out.PixelOffsetMode = [PixelOffsetMode]::Half
        $out.DrawImage($canvas, [Rectangle]::new(0, 0, $Size, $Size))
        return $bitmap
    } finally {
        foreach ($obj in $out, $g, $canvas, $tile, $bg, $pink, $star, $gold) { $obj.Dispose() }
    }
}

function Get-IconFrame([Bitmap]$Bitmap) {
    $size = $Bitmap.Width
    $stream = [MemoryStream]::new()
    $writer = [BinaryWriter]::new($stream)
    try {
        if ($size -eq 256) {
            $Bitmap.Save($stream, [ImageFormat]::Png)
        } else {
            # Uncompressed, bottom-up 32-bit DIB for classic Win32 resource readers.
            $stride = [int]([Math]::Ceiling($size / 32.0) * 4)
            $mask = [byte[]]::new($stride * $size)
            foreach ($v in 40, $size, (2 * $size), 0x00200001, 0, (4 * $size * $size), 0, 0, 0, 0) {
                $writer.Write([int]$v)
            }
            for ($y = $size - 1; $y -ge 0; $y--) {
                for ($x = 0; $x -lt $size; $x++) {
                    $color = $Bitmap.GetPixel($x, $y)
                    $writer.Write($color.ToArgb())
                    if ($color.A -eq 0) {
                        $k = ($size - 1 - $y) * $stride + ($x -shr 3)
                        $mask[$k] = $mask[$k] -bor (128 -shr ($x % 8))
                    }
                }
            }
            $writer.Write($mask)
        }
        return ,$stream.ToArray()
    } finally { $writer.Dispose() }
}

$sizes = 16, 20, 24, 32, 40, 48, 64, 128, 256
$ico = [MemoryStream]::new()
$directory = [BinaryWriter]::new($ico)
try {
    $directory.Write([uint16]0)
    $directory.Write([uint16]1)
    $directory.Write([uint16]$sizes.Count)
    $offset = 6 + 16 * $sizes.Count
    $frames = @{}
    foreach ($size in $sizes) {
        $bitmap = New-CrestBitmap $size
        try { $frames[$size] = Get-IconFrame $bitmap } finally { $bitmap.Dispose() }
        $edge = [byte]($size % 256)
        $directory.Write([byte[]]@($edge, $edge, 0, 0))
        $directory.Write([uint16]1)
        $directory.Write([uint16]32)
        $directory.Write([uint32]$frames[$size].Length)
        $directory.Write([uint32]$offset)
        $offset += $frames[$size].Length
    }
    foreach ($size in $sizes) { $directory.Write($frames[$size]) }
    [File]::WriteAllBytes((Join-Path $PSScriptRoot 'pukey.png'), $frames[256])
    [File]::WriteAllBytes((Join-Path $PSScriptRoot 'pukey.ico'), $ico.ToArray())
} finally { $directory.Dispose() }
