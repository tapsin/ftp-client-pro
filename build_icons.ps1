$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$source = [Drawing.Image]::FromFile("$PSScriptRoot/ilrehberim-icon250x250.png")
$sizes = 16,20,24,28,32,36,40,44,48,56,60,64,72,80,96,128,256
$stream = [IO.MemoryStream]::new()
$writer = [IO.BinaryWriter]::new($stream)
try {
    $writer.Write([uint16]0)
    $writer.Write([uint16]1)
    $writer.Write([uint16]$sizes.Count)
    $offset = 6 + 16 * $sizes.Count
    foreach ($n in $sizes) {
        $bitmap = [Drawing.Bitmap]::new($n,$n)
        $graphics = [Drawing.Graphics]::FromImage($bitmap)
        $png = [IO.MemoryStream]::new()
        try {
            $graphics.InterpolationMode = 'HighQualityBicubic'
            $graphics.PixelOffsetMode = 'HighQuality'
            $height = [int]($n * $source.Height / $source.Width)
            $graphics.DrawImage($source,0,[int](($n-$height)/2),$n,$height)
            $bitmap.Save($png,[Drawing.Imaging.ImageFormat]::Png)
            # ICO encodes a 256-pixel dimension as zero.
            $writer.Write([byte]($n % 256))
            $writer.Write([byte]($n % 256))
            $writer.Write([uint16]0)
            $writer.Write([uint16]1)
            $writer.Write([uint16]32)
            $writer.Write([uint32]$png.Length)
            $writer.Write([uint32]$offset)
            $next = $stream.Position
            $stream.Position = $offset
            $writer.Write($png.ToArray())
            $offset = $stream.Position
            $stream.Position = $next
        } finally {
            $graphics.Dispose()
            $bitmap.Dispose()
            $png.Dispose()
        }
    }
    foreach ($name in 'owl_icon.ico','icon.ico') {
        [IO.File]::WriteAllBytes("$PSScriptRoot/$name",$stream.ToArray())
    }
} finally {
    $writer.Dispose()
    $stream.Dispose()
    $source.Dispose()
}
