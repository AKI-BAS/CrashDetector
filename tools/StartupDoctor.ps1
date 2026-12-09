<#
CrashDetector Startup Doctor: for a Revit version that will not start.

A plain window, no typing. It needs no Revit running, so it also works when
no Revit version starts at all. Open it with StartupDoctor.vbs (double-click,
or the desktop shortcut it can make), or from the ribbon button.

It tries the usual fixes one at a time. Before each try it renames or copies
what it changes, starts Revit, and puts everything back if Revit still does
not start. It never deletes anything and never touches models, journals or
the Collaboration Cache.

    StartupDoctor.vbs                     the window
    StartupDoctor.ps1 -Version 2025       the window, Revit 2025 picked
    StartupDoctor.ps1 -Undo               put back anything an interrupted run left changed

Log:   %LOCALAPPDATA%\CrashDetector\startup-doctor\startup-doctor.log
Undo:  %LOCALAPPDATA%\CrashDetector\startup-doctor\undo.json
Windows PowerShell 5.1. Plain ASCII on purpose.
#>
param(
    [string]$Version = "",
    [switch]$Undo
)

$ErrorActionPreference = "Stop"
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Home_ = Join-Path $env:LOCALAPPDATA "CrashDetector\startup-doctor"
$LogFile = Join-Path $Home_ "startup-doctor.log"
$UndoFile = Join-Path $Home_ "undo.json"
$Tag = ".cd-off-$Stamp"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$UiDir = Join-Path $Here "..\lib\crashdetector\ui"
New-Item -ItemType Directory -Force -Path $Home_ | Out-Null

function Log([string]$msg) {
    $line = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    try { Add-Content -Path $LogFile -Value $line -Encoding UTF8 } catch { }
}

# ---------------------------------------------------------------- undo record

function Read-Record {
    if (-not (Test-Path $UndoFile)) { return @() }
    $raw = Get-Content -Path $UndoFile -Raw -Encoding UTF8
    if (-not $raw -or -not $raw.Trim()) { return @() }
    # Windows PowerShell hands back a JSON array as one object: pipe it to get the items
    return @(ConvertFrom-Json -InputObject $raw | ForEach-Object { $_ })
}

function Write-Record($entries) {
    $list = @($entries)
    if ($list.Count -eq 0) { Set-Content -Path $UndoFile -Value "[]" -Encoding UTF8; return }
    $json = ConvertTo-Json -InputObject $list -Depth 4
    Set-Content -Path $UndoFile -Value $json -Encoding UTF8
}

function Add-Record([string]$step, [string]$kind, [string]$from, [string]$to) {
    $entries = @(Read-Record)
    $entries += [pscustomobject]@{ step = $step; kind = $kind; from = $from; to = $to; when = $Stamp }
    Write-Record $entries
}

# Rename a file or folder out of the way and write it down.
function Move-Aside([string]$step, [string]$path) {
    if (-not (Test-Path -LiteralPath $path)) { return $false }
    $dest = $path + $Tag
    Move-Item -LiteralPath $path -Destination $dest
    Add-Record $step "moved" $path $dest
    Log "  renamed  $path  ->  $dest"
    $script:Changed += "Renamed " + (Split-Path $path -Leaf) + " in " + (Split-Path $path -Parent)
    return $true
}

# Keep a copy of a file before editing it, and write it down.
function Copy-Before([string]$step, [string]$path) {
    $dest = $path + ".cd-backup-$Stamp"
    Copy-Item -LiteralPath $path -Destination $dest
    Add-Record $step "copied" $path $dest
    Log "  copied  $path  ->  $dest"
}

# Put back everything one step changed (or every step with $step = "*").
# Returns the number of things it could not put back.
function Undo-Step([string]$step) {
    $entries = @(Read-Record)
    $keep = @()
    $mine = @($entries | Where-Object { $step -eq "*" -or $_.step -eq $step })
    [array]::Reverse($mine)
    foreach ($e in $mine) {
        try {
            if (Test-Path -LiteralPath $e.from) {
                # Revit made a new one meanwhile: move it aside, never delete it
                $fresh = $e.from + ".cd-new-" + (Get-Date -Format "yyyyMMdd-HHmmss")
                Move-Item -LiteralPath $e.from -Destination $fresh
                Log "  moved the new $($e.from) to $fresh"
            }
            Move-Item -LiteralPath $e.to -Destination $e.from
            Log "  put back  $($e.from)"
        } catch {
            Log "  could not put back $($e.from): $($_.Exception.Message)"
            $keep += $e
        }
    }
    $others = @($entries | Where-Object { -not ($step -eq "*" -or $_.step -eq $step) })
    Write-Record (@($others) + @($keep))
    return $keep.Count
}

if ($Undo) {
    $n = @(Read-Record).Count
    if ($n -gt 0) { $left = Undo-Step "*"; Log "Undo from the command line: $n changes, $left left" }
    exit 0
}

# ---------------------------------------------------------------- Revit

function Get-Versions {
    $out = @()
    foreach ($root in @($env:ProgramFiles, ${env:ProgramW6432})) {
        if (-not $root) { continue }
        Get-ChildItem -Path (Join-Path $root "Autodesk") -Directory -Filter "Revit 20*" -ErrorAction SilentlyContinue |
            ForEach-Object {
                $exe = Join-Path $_.FullName "Revit.exe"
                if (Test-Path $exe) {
                    $v = $_.Name -replace "^Revit ", ""
                    if (-not ($out | Where-Object { $_.Version -eq $v })) {
                        $out += [pscustomobject]@{ Version = $v; Exe = $exe }
                    }
                }
            }
    }
    return @($out | Sort-Object Version -Descending)
}

function Get-Running([string]$ver) {
    return @(Get-Process -Name Revit -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path -like "*\Revit $ver\*" })
}

function Journal-Dir([string]$ver) {
    return Join-Path $env:LOCALAPPDATA "Autodesk\Revit\Autodesk Revit $ver\Journals"
}

# Revit keeps its journal open, so read it with sharing on.
function Read-Shared([string]$path) {
    $fs = New-Object IO.FileStream($path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
    try {
        $sr = New-Object IO.StreamReader($fs, [Text.Encoding]::Default)
        return $sr.ReadToEnd()
    } finally { $fs.Dispose() }
}

# How the newest journal written after $since ends: started, crashed, or "" (no word yet).
function Start-Result([string]$ver, [datetime]$since) {
    $j = Get-ChildItem -Path (Journal-Dir $ver) -Filter "journal.*.txt" -ErrorAction SilentlyContinue |
        Where-Object { $_.LastWriteTime -ge $since.AddSeconds(-5) } |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $j) { return "" }
    try { $text = Read-Shared $j.FullName } catch { return "" }
    if ($text.Contains("doStartupWarnings")) { return "started" }
    if ($text -match "ExceptionCode=0x") { return "crashed" }
    return ""
}

# Plain sentences about the last start, for "What we found".
function Find-Journal([string]$ver) {
    $j = Get-ChildItem -Path (Journal-Dir $ver) -Filter "journal.*.txt" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $j) { return @("No journals found for Revit $ver, so there is no record of how it stopped.") }
    $text = Read-Shared $j.FullName
    $when = $j.LastWriteTime.ToString("d MMM, HH:mm")
    $started = $text.Contains("doStartupWarnings")
    $addins = ([regex]::Matches($text, "Starting External")).Count
    $out = @()
    if ($started) {
        $out += "The last time (" + $when + "), Revit $ver did get to its Home screen. If it fails now, the fixes below still apply."
    } elseif ($addins -eq 0) {
        $out += "The last time (" + $when + "), Revit $ver stopped while starting, before any add-in had loaded. That points at Revit itself or this computer, not at your models or add-ins."
    } else {
        $out += "The last time (" + $when + "), Revit $ver stopped while starting, after $addins add-ins had loaded."
    }
    Log "Journal $($j.FullName): started=$started addins=$addins"
    return $out
}

function Find-EventLog([string]$ver) {
    try {
        $ev = Get-WinEvent -FilterHashtable @{ LogName = "Application"; Id = 1000; StartTime = (Get-Date).AddDays(-3) } -ErrorAction Stop |
            Where-Object { $_.Message -match "Revit $ver\\Revit\.exe" } | Select-Object -First 1
    } catch { $ev = $null }
    if (-not $ev) { return @() }
    $mod = ""
    if ($ev.Message -match "Faulting module name: ([^,\r\n]+)") { $mod = $Matches[1].Trim() }
    Log "Event Log: faulting module $mod"
    $low = $mod.ToLower()
    if ($low -match "nvwgf|nvoglv|atig|atio|amdx|igd|igc|d3d|dxgi|opengl") {
        return @("Windows recorded the crash in the graphics driver ($mod). Updating the driver from NVIDIA, AMD or Intel is worth doing, and the 'Graphics card off' fix below tests it.")
    } elseif ($low -match "ucrtbase|vcruntime|msvcp") {
        return @("Windows recorded the crash in the Microsoft Visual C++ runtime ($mod). If the fixes below don't help, repair 'Microsoft Visual C++ 2015-2022 Redistributable' in Installed apps.")
    } elseif ($low -match "cef|libcef") {
        return @("Windows recorded the crash in Revit's built-in web view ($mod). The 'Fresh web cache' fix below is the one to watch.")
    } elseif ($mod) {
        return @("Windows recorded the crash in $mod. That doesn't name the cause on its own.")
    }
    return @()
}

function Find-Remote {
    $rdp = $env:SESSIONNAME -like "RDP-*"
    $adapters = @(Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | ForEach-Object { $_.Name })
    $remote = $adapters | Where-Object { $_ -match "Remote Display|rdpidd|Indirect Display" }
    Log "Display: $($adapters -join ', ') session=$($env:SESSIONNAME)"
    if ($rdp -or $remote) {
        return @("You are on Remote Desktop. Some Revit versions crash while starting over Remote Desktop while others work. If you can, try once at the computer itself.")
    }
    return @()
}

# ---------------------------------------------------------------- the fixes

function Step-Ini([string]$ver) {
    $dir = Join-Path $env:APPDATA "Autodesk\Revit\Autodesk Revit $ver"
    $any = Move-Aside "ini" (Join-Path $dir "Revit.ini")
    Get-ChildItem -Path $dir -Recurse -Filter "UIState.dat" -ErrorAction SilentlyContinue |
        ForEach-Object { if (Move-Aside "ini" $_.FullName) { $any = $true } }
    return $any
}

function Step-Graphics([string]$ver) {
    $ini = Join-Path $env:APPDATA "Autodesk\Revit\Autodesk Revit $ver\Revit.ini"
    if (-not (Test-Path $ini)) { return $false }
    # Revit.ini is usually UTF-16; keep whatever it is
    $head = [IO.File]::ReadAllBytes($ini)
    $enc = "Default"
    if ($head.Length -ge 2 -and $head[0] -eq 0xFF -and $head[1] -eq 0xFE) { $enc = "Unicode" }
    $text = Get-Content -LiteralPath $ini -Raw -Encoding $enc
    Copy-Before "graphics" $ini
    if ($text -match "(?m)^UseGraphicsHardware\s*=.*$") {
        $text = $text -replace "(?m)^UseGraphicsHardware\s*=.*$", "UseGraphicsHardware=0"
    } elseif ($text -match "\[Graphics\]") {
        $text = $text -replace "\[Graphics\]", "[Graphics]`r`nUseGraphicsHardware=0"
    } else {
        $text = $text.TrimEnd() + "`r`n[Graphics]`r`nUseGraphicsHardware=0`r`n"
    }
    Set-Content -LiteralPath $ini -Value $text -Encoding $enc -NoNewline
    $script:Changed += "Set UseGraphicsHardware=0 in Revit.ini (a copy of the old one is kept)"
    return $true
}

function Step-Cef([string]$ver) {
    $any = $false
    foreach ($root in @((Join-Path $env:LOCALAPPDATA "Autodesk\Revit\Autodesk Revit $ver"),
                        (Join-Path $env:APPDATA "Autodesk\Revit\Autodesk Revit $ver"))) {
        Get-ChildItem -Path $root -Directory -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -match "^cef" -and $_.Name -notmatch "\.cd-" } |
            ForEach-Object { if (Move-Aside "cef" $_.FullName) { $any = $true } }
    }
    return $any
}

function Step-Addins([string]$ver) {
    $any = $false
    foreach ($root in @($env:APPDATA, $env:ProgramData)) {
        $p = Join-Path $root "Autodesk\Revit\Addins\$ver"
        try { if (Move-Aside "addins" $p) { $any = $true } }
        catch { $script:Problems += "Could not switch off $p. That folder needs administrator rights."; Log "  $p : $($_.Exception.Message)" }
    }
    return $any
}

function Step-Bundles([string]$ver) {
    $any = $false
    foreach ($root in @($env:APPDATA, $env:ProgramData)) {
        $p = Join-Path $root "Autodesk\ApplicationPlugins"
        try { if (Move-Aside "bundles" $p) { $any = $true } }
        catch { $script:Problems += "Could not switch off $p. That folder needs administrator rights."; Log "  $p : $($_.Exception.Message)" }
    }
    return $any
}

$Steps = @(
    @{ Id = "ini"; Name = "Fresh settings"; Fn = "Step-Ini";
       Plain = "Revit starts with default settings and a default screen layout, as if newly installed. Your own settings are kept aside and come back if this doesn't help." },
    @{ Id = "graphics"; Name = "Graphics card off"; Fn = "Step-Graphics";
       Plain = "Revit draws with the processor instead of the graphics card. Views may be a little slower, nothing else changes." },
    @{ Id = "cef"; Name = "Fresh web cache"; Fn = "Step-Cef";
       Plain = "The Home screen and sign-in window use a small built-in browser. Its cache is set aside so Revit builds a new one." },
    @{ Id = "addins"; Name = "Add-ins off for this version"; Fn = "Step-Addins";
       Plain = "Only Autodesk's own add-ins load. If Revit starts now, one of your add-ins is the cause." },
    @{ Id = "bundles"; Name = "Shared add-ins off"; Fn = "Step-Bundles";
       Plain = "Add-ins installed for every Revit version (the ApplicationPlugins folder) are switched off. Other Revit versions won't have them either until this is put back." }
)

# ---------------------------------------------------------------- window

Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase

$Xaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="CrashDetector: Startup Doctor" Width="900" Height="760" MinWidth="720" MinHeight="560"
        WindowStartupLocation="CenterScreen" Background="#FAFAF8"
        UseLayoutRounding="True" TextOptions.TextFormattingMode="Display">
<Window.Resources>
  <Style x:Key="Primary" TargetType="Button">
    <Setter Property="Foreground" Value="White"/>
    <Setter Property="Background" Value="#16181D"/>
    <Setter Property="Cursor" Value="Hand"/>
    <Setter Property="FontSize" Value="14"/>
    <Setter Property="Template"><Setter.Value>
      <ControlTemplate TargetType="Button">
        <Border x:Name="B" Background="{TemplateBinding Background}" CornerRadius="6" Padding="18,12">
          <ContentPresenter HorizontalAlignment="Left" VerticalAlignment="Center"/>
        </Border>
        <ControlTemplate.Triggers>
          <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="B" Property="Background" Value="#2C2F36"/></Trigger>
          <Trigger Property="IsEnabled" Value="False"><Setter TargetName="B" Property="Opacity" Value="0.4"/></Trigger>
        </ControlTemplate.Triggers>
      </ControlTemplate>
    </Setter.Value></Setter>
  </Style>
  <Style x:Key="Secondary" TargetType="Button">
    <Setter Property="Foreground" Value="#16181D"/>
    <Setter Property="Background" Value="White"/>
    <Setter Property="Cursor" Value="Hand"/>
    <Setter Property="FontSize" Value="14"/>
    <Setter Property="Template"><Setter.Value>
      <ControlTemplate TargetType="Button">
        <Border x:Name="B" Background="{TemplateBinding Background}" BorderBrush="#C9C7C0"
                BorderThickness="1" CornerRadius="6" Padding="18,11">
          <ContentPresenter HorizontalAlignment="Left" VerticalAlignment="Center"/>
        </Border>
        <ControlTemplate.Triggers>
          <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="B" Property="BorderBrush" Value="#16181D"/></Trigger>
          <Trigger Property="IsEnabled" Value="False"><Setter TargetName="B" Property="Opacity" Value="0.4"/></Trigger>
        </ControlTemplate.Triggers>
      </ControlTemplate>
    </Setter.Value></Setter>
  </Style>
  <Style x:Key="Pick" TargetType="Button">
    <Setter Property="Background" Value="White"/>
    <Setter Property="Cursor" Value="Hand"/>
    <Setter Property="HorizontalContentAlignment" Value="Stretch"/>
    <Setter Property="Template"><Setter.Value>
      <ControlTemplate TargetType="Button">
        <Border x:Name="B" Background="{TemplateBinding Background}" BorderBrush="#E6E4DE"
                BorderThickness="1" CornerRadius="8" Padding="20,16" Margin="0,0,0,10">
          <ContentPresenter/>
        </Border>
        <ControlTemplate.Triggers>
          <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="B" Property="BorderBrush" Value="#5A63F0"/></Trigger>
        </ControlTemplate.Triggers>
      </ControlTemplate>
    </Setter.Value></Setter>
  </Style>
</Window.Resources>
<DockPanel Margin="40,30,40,26">
  <StackPanel DockPanel.Dock="Top">
    <StackPanel Orientation="Horizontal">
      <Image x:Name="Logo" Width="22" Height="22" Margin="0,0,10,0"/>
      <TextBlock x:Name="Brand" Text="CrashDetector" FontSize="15" VerticalAlignment="Center" Foreground="#4A4943"/>
      <TextBlock x:Name="Crumb" FontSize="13" VerticalAlignment="Center" Foreground="#8A8880" Margin="14,1,0,0"/>
    </StackPanel>
    <TextBlock x:Name="Title1" FontSize="36" Margin="0,18,0,0" TextWrapping="Wrap"/>
    <TextBlock x:Name="Intro" FontSize="14.5" Foreground="#4A4943" TextWrapping="Wrap" Margin="0,8,0,18" MaxWidth="700" HorizontalAlignment="Left"/>
  </StackPanel>
  <DockPanel DockPanel.Dock="Bottom" Margin="0,18,0,0" LastChildFill="False">
    <Button x:Name="Go" DockPanel.Dock="Left" Style="{StaticResource Primary}" Margin="0,0,10,0"/>
    <Button x:Name="Alt" DockPanel.Dock="Left" Style="{StaticResource Secondary}" Margin="0,0,10,0"/>
    <Button x:Name="CloseBtn" DockPanel.Dock="Right" Style="{StaticResource Secondary}" Content="Close"/>
  </DockPanel>
  <TextBlock x:Name="Status" DockPanel.Dock="Bottom" FontSize="13.5" Foreground="#5A63F0" TextWrapping="Wrap" Margin="0,14,0,0"/>
  <ScrollViewer VerticalScrollBarVisibility="Auto">
    <StackPanel x:Name="Body"/>
  </ScrollViewer>
</DockPanel>
</Window>
"@

$Win = [Windows.Markup.XamlReader]::Parse($Xaml)
function El([string]$name) { return $Win.FindName($name) }

$INK = "#16181D"; $BODY = "#4A4943"; $PENCIL = "#8A8880"; $LINE = "#E6E4DE"; $BLUE = "#5A63F0"; $TINT = "#EEF0FF"; $SOFT = "#F1F0EB"
$ThickConv = New-Object Windows.ThicknessConverter
function Thick([string]$s) { return $ThickConv.ConvertFromString($s) }
function Brush([string]$hex) { return New-Object Windows.Media.SolidColorBrush ([Windows.Media.ColorConverter]::ConvertFromString($hex)) }

function Get-Font([string]$name) {
    try {
        $dir = (Resolve-Path (Join-Path $UiDir "fonts")).Path
        $uri = New-Object Uri ("file:///" + $dir.Replace("\", "/") + "/")
        return New-Object Windows.Media.FontFamily ($uri, "./#$name")
    } catch { return New-Object Windows.Media.FontFamily ("Segoe UI") }
}
$FBody = Get-Font "CD Inter"; $FBold = Get-Font "CD Inter SemiBold"; $FHead = Get-Font "CD Inter Tight Light"; $FHead2 = Get-Font "CD Inter Tight"
$Win.FontFamily = $FBody
(El "Brand").FontFamily = $FHead2
try {
    $logo = (Resolve-Path (Join-Path $UiDir "art\logo.png")).Path
    (El "Logo").Source = New-Object Windows.Media.Imaging.BitmapImage (New-Object Uri $logo)
} catch { }

function New-Text([string]$value, [double]$size = 14, [string]$color = $INK, $font = $null, [string]$margin = "0") {
    $t = New-Object Windows.Controls.TextBlock
    $t.Text = $value
    $t.FontSize = $size
    $t.Foreground = Brush $color
    $t.TextWrapping = "Wrap"
    if ($font) { $t.FontFamily = $font }
    $t.Margin = Thick $margin
    return $t
}

function New-Card([string]$margin = "0,0,0,12") {
    $b = New-Object Windows.Controls.Border
    $b.Background = Brush "#FFFFFF"
    $b.BorderBrush = Brush $LINE
    $b.BorderThickness = Thick "1"
    $b.CornerRadius = New-Object Windows.CornerRadius 8
    $b.Padding = Thick "20,16"
    $b.Margin = Thick $margin
    $sp = New-Object Windows.Controls.StackPanel
    $b.Child = $sp
    [void](El "Body").Children.Add($b)
    return $sp
}

function New-Pill([string]$value, [string]$kind) {
    $b = New-Object Windows.Controls.Border
    if ($kind -eq "bad") { $b.Background = Brush $TINT; $fg = $BLUE } elseif ($kind -eq "now") { $b.Background = Brush $INK; $fg = "#FFFFFF" } else { $b.Background = Brush $SOFT; $fg = $BODY }
    $b.CornerRadius = New-Object Windows.CornerRadius 4
    $b.Padding = Thick "8,3,8,4"
    $b.VerticalAlignment = "Center"
    $b.Child = New-Text $value 12 $fg
    return $b
}

function Set-Title([string]$dark, [string]$grey) {
    $t = El "Title1"
    $t.FontFamily = $FHead
    $t.Inlines.Clear()
    $r1 = New-Object Windows.Documents.Run ($dark + " ")
    $r1.Foreground = Brush $INK
    $r2 = New-Object Windows.Documents.Run ($grey)
    $r2.Foreground = Brush $PENCIL
    $t.Inlines.Add($r1)
    $t.Inlines.Add($r2)
}

function Set-Buttons([string]$go, [string]$alt) {
    $g = El "Go"; $a = El "Alt"
    if ($go) { $g.Content = $go; $g.Visibility = "Visible" } else { $g.Visibility = "Collapsed" }
    if ($alt) { $a.Content = $alt; $a.Visibility = "Visible" } else { $a.Visibility = "Collapsed" }
}

# ---------------------------------------------------------------- state

$script:State = "pick"
$script:Ver = ""
$script:Exe = ""
$script:Found = @()
$script:Index = 0
$script:Outcome = @{}          # step id -> "skipped" | "nothing" | "failed" | "fixed" | "error"
$script:Changed = @()
$script:Problems = @()
$script:LaunchTime = Get-Date
$script:Proc = $null
$script:AfterClose = $null
$script:Fixed = $null
$script:Auto = ""
$Versions = Get-Versions

function Show-Steps {
    $box = New-Card
    [void]$box.Children.Add((New-Text "The fixes, one at a time" 13 $INK $FBold "0,0,0,12"))
    for ($i = 0; $i -lt $Steps.Count; $i++) {
        $s = $Steps[$i]
        $row = New-Object Windows.Controls.DockPanel
        $row.Margin = Thick "0,0,0,9"
        $o = $script:Outcome[$s.Id]
        $word = ""; $kind = "ok"
        if ($o -eq "failed") { $word = "Didn't help, put back" }
        elseif ($o -eq "skipped") { $word = "Skipped" }
        elseif ($o -eq "nothing") { $word = "Nothing to change" }
        elseif ($o -eq "error") { $word = "Couldn't try it" }
        elseif ($o -eq "fixed") { $word = "Fixed it"; $kind = "bad" }
        elseif ($i -eq $script:Index -and $script:State -in @("step", "testing", "closing")) { $word = "Now"; $kind = "now" }
        if ($word) { $p = New-Pill $word $kind; [Windows.Controls.DockPanel]::SetDock($p, "Right"); [void]$row.Children.Add($p) }
        $color = $INK
        if ($o) { $color = $PENCIL }
        [void]$row.Children.Add((New-Text ("{0}.  {1}" -f ($i + 1), $s.Name) 14 $color))
        [void]$box.Children.Add($row)
    }
}

function Render {
    $body = El "Body"
    $body.Children.Clear()
    (El "Status").Text = ""
    (El "Go").IsEnabled = $true
    (El "Alt").IsEnabled = $true
    if ($script:Ver) { (El "Crumb").Text = "Startup Doctor  /  Revit $($script:Ver)" } else { (El "Crumb").Text = "Startup Doctor" }

    switch ($script:State) {
        "leftover" {
            $n = @(Read-Record).Count
            Set-Title "Some changes are still in place." "From an earlier run."
            (El "Intro").Text = "The Startup Doctor was closed before it finished, so $n renamed file(s) or folder(s) haven't been put back yet. Put them back first so you start from how things were."
            $c = New-Card
            foreach ($e in @(Read-Record)) { [void]$c.Children.Add((New-Text $e.from 12.5 $BODY $null "0,0,0,4")) }
            Set-Buttons "Put them back" "Leave them as they are"
        }
        "pick" {
            Set-Title "Revit won't start?" "Let's find out why."
            (El "Intro").Text = "Pick the version that won't open. You'll go through a few safe fixes, one at a time. Before each one, what changes is set aside, never deleted, and it's put back if it doesn't help. Your models are never touched."
            if ($Versions.Count -eq 0) {
                $c = New-Card
                [void]$c.Children.Add((New-Text "No Revit was found in Program Files\Autodesk." 14 $INK))
            }
            foreach ($v in $Versions) {
                $b = New-Object Windows.Controls.Button
                $b.Style = $Win.FindResource("Pick")
                $dp = New-Object Windows.Controls.DockPanel
                $running = (Get-Running $v.Version).Count -gt 0
                if ($running) { $p = New-Pill "Running now" "ok" } else { $p = New-Pill "Choose" "ok" }
                [Windows.Controls.DockPanel]::SetDock($p, "Right")
                [void]$dp.Children.Add($p)
                $sp = New-Object Windows.Controls.StackPanel
                [void]$sp.Children.Add((New-Text ("Revit " + $v.Version) 18 $INK $FBold))
                $sub = "Installed"
                if ($running) { $sub = "Open right now, so this one starts fine" }
                [void]$sp.Children.Add((New-Text $sub 12.5 $PENCIL $null "0,3,0,0"))
                [void]$dp.Children.Add($sp)
                $b.Content = $dp
                $b.Tag = $v
                $b.Add_Click({ param($s, $e) Safe { Pick-Version $s.Tag } })
                [void]$body.Children.Add($b)
            }
            $link = New-Object Windows.Controls.Button
            $link.Style = $Win.FindResource("Secondary")
            $link.Content = "Put a Startup Doctor shortcut on my desktop"
            $link.HorizontalAlignment = "Left"
            $link.Margin = Thick "0,8,0,0"
            $link.Add_Click({ Safe { Make-Shortcut } })
            [void]$body.Children.Add($link)
            [void]$body.Children.Add((New-Text "Then you can open it even when no Revit starts." 12.5 $PENCIL $null "0,6,0,0"))
            Set-Buttons "" ""
        }
        "found" {
            Set-Title "Revit $($script:Ver)." "Here's what we found."
            (El "Intro").Text = "Next, the fixes below, one at a time. After each one, Revit $($script:Ver) is started for you, and you tell us if it opened."
            $c = New-Card
            [void]$c.Children.Add((New-Text "What we found" 13 $INK $FBold "0,0,0,10"))
            foreach ($f in $script:Found) { [void]$c.Children.Add((New-Text $f 14 $BODY $null "0,0,0,8")) }
            Show-Steps
            Set-Buttons "Start with fix 1" "Pick another version"
        }
        "step" {
            $s = $Steps[$script:Index]
            Set-Title ("Fix {0} of {1}:" -f ($script:Index + 1), $Steps.Count) $s.Name
            (El "Intro").Text = $s.Plain
            Show-Steps
            Set-Buttons "Try this fix" "Skip it"
            if ((Get-Running $script:Ver).Count -gt 0) {
                (El "Status").Text = "Revit $($script:Ver) is open (or its error box is). Close it first, then press Try this fix."
            }
        }
        "testing" {
            Set-Title "Is Revit $($script:Ver) starting?" "Wait for its Home screen."
            (El "Intro").Text = "Revit $($script:Ver) has been started for you. This can take a minute. When it shows its Home screen, or when it crashes or closes, press the matching button."
            if ($script:Changed.Count -gt 0) {
                $c = New-Card
                [void]$c.Children.Add((New-Text "What was changed for this try" 13 $INK $FBold "0,0,0,8"))
                foreach ($x in $script:Changed) { [void]$c.Children.Add((New-Text $x 12.5 $BODY $null "0,0,0,4")) }
            }
            Show-Steps
            Set-Buttons "It opened" "It crashed or closed"
            if ($script:Auto -eq "started") { (El "Status").Text = "Revit $($script:Ver) has reached its Home screen." }
            elseif ($script:Auto -eq "crashed") { (El "Status").Text = "Revit $($script:Ver) crashed while starting." }
            else { (El "Status").Text = "Watching Revit $($script:Ver) start..." }
        }
        "closing" {
            Set-Title "Close Revit $($script:Ver)." "Then we carry on."
            (El "Intro").Text = "If an error box is still showing, close it too. The next step starts by itself once Revit $($script:Ver) has closed."
            Show-Steps
            Set-Buttons "" ""
            (El "Status").Text = "Waiting for Revit $($script:Ver) to close..."
        }
        "fixed" {
            $s = $script:Fixed
            Set-Title "That fixed it." $s.Name
            if ($s.Id -eq "addins" -or $s.Id -eq "bundles") {
                (El "Intro").Text = "One of your add-ins stops Revit $($script:Ver) from starting. Close Revit, then put the add-ins back. To find which one, use CrashDetector's Speed Check in Revit to switch add-ins off one at a time."
                Set-Buttons "Put the add-ins back" ""
            } else {
                (El "Intro").Text = "Keep the change and Revit $($script:Ver) keeps starting. Your old files stay next to the new ones with '.cd-off' or '.cd-backup' in their name, in case you want them later."
                Set-Buttons "Keep it" "Put it back"
            }
            Show-Steps
        }
        "none" {
            Set-Title "None of the usual fixes helped." "Everything is back as it was."
            (El "Intro").Text = "That usually means Revit $($script:Ver) itself is damaged. Repairing it keeps your settings and takes about 15 minutes."
            $c = New-Card
            [void]$c.Children.Add((New-Text "What to do next" 13 $INK $FBold "0,0,0,10"))
            [void]$c.Children.Add((New-Text "1.  Open Installed apps (the button below)." 14 $BODY $null "0,0,0,6"))
            [void]$c.Children.Add((New-Text "2.  Find Autodesk Revit $($script:Ver), click the three dots, then Modify, then Repair." 14 $BODY $null "0,0,0,6"))
            [void]$c.Children.Add((New-Text "3.  If that doesn't help, reinstall it from Autodesk Access. Updating Windows and the graphics driver first is worth it." 14 $BODY $null "0,0,0,6"))
            Show-Steps
            Set-Buttons "Open Installed apps" ""
        }
        "done" {
            Set-Title "All done." "You can close this window."
            (El "Intro").Text = "A record of what was tried is in $LogFile."
            Set-Buttons "" ""
        }
    }
    foreach ($p in $script:Problems) {
        $c = New-Card
        [void]$c.Children.Add((New-Text $p 13.5 $BLUE))
    }
}

# Every click goes through here: an error is logged and shown, never a crash.
function Safe([scriptblock]$what) {
    try { & $what } catch {
        Log "ERROR: $($_.Exception.Message) $($_.ScriptStackTrace)"
        (El "Status").Text = "That didn't work: $($_.Exception.Message). Details are in $LogFile."
    }
}

function Pick-Version($v) {
    $script:Ver = $v.Version
    $script:Exe = $v.Exe
    $script:Outcome = @{}
    $script:Problems = @()
    $script:Index = 0
    Log "Picked Revit $($v.Version) ($($v.Exe))"
    $f = @()
    $f += Find-Journal $v.Version
    $f += Find-EventLog $v.Version
    $f += Find-Remote
    $script:Found = $f
    $script:State = "found"
    Render
}

function Next-Step {
    $script:Index++
    $script:Changed = @()
    if ($script:Index -ge $Steps.Count) {
        [void](Undo-Step "*")
        $script:State = "none"
        Log "Nothing helped; everything put back"
    } else {
        $script:State = "step"
    }
    Render
}

function Try-Step {
    if ((Get-Running $script:Ver).Count -gt 0) {
        (El "Status").Text = "Revit $($script:Ver) is still open (or its error box is). Close it first, then press Try this fix."
        return
    }
    $s = $Steps[$script:Index]
    $script:Changed = @()
    Log "Try: $($s.Name)"
    try { $changed = & $s.Fn $script:Ver } catch {
        Log "  failed: $($_.Exception.Message)"
        [void](Undo-Step $s.Id)
        $script:Outcome[$s.Id] = "error"
        Next-Step
        return
    }
    if (-not $changed) { $script:Outcome[$s.Id] = "nothing"; Next-Step; return }
    $script:Auto = ""
    $script:LaunchTime = Get-Date
    $script:Proc = Start-Process -FilePath $script:Exe -PassThru
    $script:State = "testing"
    Render
}

function Step-Failed {
    $s = $Steps[$script:Index]
    $script:Outcome[$s.Id] = "failed"
    Log "  did not help: $($s.Name)"
    $script:AfterClose = { [void](Undo-Step $Steps[$script:Index].Id); Next-Step }
    $script:State = "closing"
    Render
}

function Step-Worked {
    $s = $Steps[$script:Index]
    $script:Outcome[$s.Id] = "fixed"
    $script:Fixed = $s
    Log "  fixed it: $($s.Name)"
    $script:State = "fixed"
    Render
}

function Make-Shortcut {
    $vbs = (Resolve-Path (Join-Path $Here "StartupDoctor.vbs")).Path
    $desk = [Environment]::GetFolderPath("Desktop")
    $sh = New-Object -ComObject WScript.Shell
    $lnk = $sh.CreateShortcut((Join-Path $desk "CrashDetector Startup Doctor.lnk"))
    $lnk.TargetPath = Join-Path $env:WINDIR "System32\wscript.exe"
    $lnk.Arguments = '"' + $vbs + '"'
    $lnk.WorkingDirectory = $Here
    $lnk.Description = "Fix a Revit version that won't start"
    $ico = Join-Path $Here "StartupDoctor.ico"
    if (Test-Path $ico) { $lnk.IconLocation = $ico }
    $lnk.Save()
    Log "Desktop shortcut made"
    (El "Status").Text = "Done. 'CrashDetector Startup Doctor' is on your desktop."
}

(El "Go").Add_Click({ Safe {
    switch ($script:State) {
        "leftover" { $left = Undo-Step "*"; if ($left -gt 0) { $script:Problems += "$left change(s) could not be put back. Close Revit and try again." }; $script:State = "pick"; Render }
        "found" { $script:Index = 0; $script:State = "step"; Render }
        "step" { Try-Step }
        "testing" { Step-Worked }
        "fixed" {
            $s = $script:Fixed
            if ($s.Id -eq "addins" -or $s.Id -eq "bundles") {
                $script:AfterClose = { [void](Undo-Step $script:Fixed.Id); $script:State = "done"; Render }
                $script:State = "closing"; Render
            } else {
                $entries = @(Read-Record | Where-Object { $_.step -ne $s.Id })
                Write-Record $entries
                Log "  kept: $($s.Name)"
                $script:State = "done"; Render
            }
        }
        "none" { Start-Process "ms-settings:appsfeatures"; $script:State = "done"; Render }
    }
} })

(El "Alt").Add_Click({ Safe {
    switch ($script:State) {
        "leftover" { $script:State = "pick"; Render }
        "found" { $script:Ver = ""; $script:State = "pick"; Render }
        "step" { $script:Outcome[$Steps[$script:Index].Id] = "skipped"; Next-Step }
        "testing" { Step-Failed }
        "fixed" {
            $script:AfterClose = { [void](Undo-Step $script:Fixed.Id); $script:State = "done"; Render }
            $script:State = "closing"; Render
        }
    }
} })

(El "CloseBtn").Add_Click({ $Win.Close() })

# Watches Revit while a fix is being tried, and waits for it to close.
$Timer = New-Object Windows.Threading.DispatcherTimer
$Timer.Interval = [TimeSpan]::FromSeconds(2)
$Timer.Add_Tick({ Safe {
    if ($script:State -eq "testing") {
        $r = Start-Result $script:Ver $script:LaunchTime
        if ($r -and $r -ne $script:Auto) { $script:Auto = $r; Render }
        # It closed again without reaching the Home screen: that fix didn't help
        $gone = $script:Proc -and $script:Proc.HasExited -and (Get-Running $script:Ver).Count -eq 0
        if ($gone -and $script:Auto -ne "started") { Step-Failed }
    } elseif ($script:State -eq "closing") {
        if ((Get-Running $script:Ver).Count -eq 0) {
            $next = $script:AfterClose
            $script:AfterClose = $null
            if ($next) { & $next }
        }
    }
} })
$Timer.Start()

$Win.Add_Closing({
    try {
        $Timer.Stop()
        # Closed mid-way: put back what is still waiting, if Revit is closed. Otherwise it is offered next time.
        if ($script:State -eq "fixed" -and $script:Fixed.Id -notin @("addins", "bundles")) {
            # Closed on "That fixed it": keep the fix, as "Keep it" would
            Write-Record @(Read-Record | Where-Object { $_.step -ne $script:Fixed.Id })
            Log "Window closed after a fix: kept $($script:Fixed.Name)"
        } elseif ($script:State -in @("step", "testing", "closing") -and $script:Ver -and (Get-Running $script:Ver).Count -eq 0) {
            [void](Undo-Step "*")
            Log "Window closed mid-way: put everything back"
        }
    } catch { }
})

Log "---- start (Version=$Version)"
if (@(Read-Record).Count -gt 0) { $script:State = "leftover" }
Render
if ($Version -and $script:State -eq "pick") {
    $pre = $Versions | Where-Object { $_.Version -eq $Version } | Select-Object -First 1
    if ($pre) { Safe { Pick-Version $pre } }
}
[void]$Win.ShowDialog()
