# -*- coding: utf-8 -*-
"""CrashDetector windows (WPF, pyRevit IronPython only).

All wording comes from crashdetector.view; this module only lays it out.
Fonts and drawings ship in this folder, so nothing loads from the internet.
"""
import os

import clr
clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")

from System import Uri, UriKind                                   # noqa: E402
from System.Windows import (Thickness, CornerRadius, TextWrapping,  # noqa: E402
                            HorizontalAlignment, VerticalAlignment, FontWeights,
                            Clipboard, GridLength, GridUnitType, Size, Visibility)
from System.Windows.Controls import (Border, StackPanel, TextBlock, Grid,  # noqa: E402
                                     ColumnDefinition, RowDefinition, Button,
                                     ListBoxItem, Orientation, Image, Canvas, WrapPanel)
from System.Windows.Documents import Run                         # noqa: E402
from System.Windows.Media import (SolidColorBrush, ColorConverter, FontFamily,  # noqa: E402
                                  Stretch)
from System.Windows.Media.Imaging import BitmapImage, BitmapCacheOption  # noqa: E402
from System.Windows.Shapes import Line                           # noqa: E402

from pyrevit import forms                                        # noqa: E402

from crashdetector import view                                   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, "fonts")
ART = os.path.join(HERE, "art")

INK, BODY, PENCIL, LINE, PAPER, BLUE, TINT, SOFT = (
    "#16181D", "#4A4943", "#8A8880", "#E6E4DE", "#FAFAF8", "#5A63F0", "#EEF0FF", "#F1F0EB")

# Drawing sizes (px in the png / 2) and where each roof is, for the labels.
ART_INFO = {
    "twin": ("art_twin.png", 560, 380, [(198, 150), (362, 150)]),
    "broken": ("art_broken.png", 320, 380, [(160, 150)]),
    "ok": ("art_ok.png", 320, 380, [(160, 150)]),
}


def brush(hex_):
    return SolidColorBrush(ColorConverter.ConvertFromString(hex_))


def font(name):
    """A bundled font, or Segoe UI when the file is missing."""
    try:
        if os.path.isdir(FONTS):
            return FontFamily(Uri("file:///" + FONTS.replace("\\", "/") + "/", UriKind.Absolute), "./#" + name)
    except Exception:   # noqa: BLE001
        pass
    return FontFamily("Segoe UI")


def bitmap(path):
    img = BitmapImage()
    img.BeginInit()
    img.UriSource = Uri("file:///" + path.replace("\\", "/"), UriKind.Absolute)
    img.CacheOption = BitmapCacheOption.OnLoad
    img.EndInit()
    return img


STYLES = u"""
<Window.Resources>
  <SolidColorBrush x:Key="Ink" Color="#16181D"/>
  <Style TargetType="ListBoxItem">
    <Setter Property="Template"><Setter.Value>
      <ControlTemplate TargetType="ListBoxItem">
        <Border x:Name="Bd" Background="Transparent" BorderBrush="Transparent"
                BorderThickness="3,0,0,0" Padding="18,12,16,12">
          <ContentPresenter/>
        </Border>
        <ControlTemplate.Triggers>
          <Trigger Property="IsMouseOver" Value="True">
            <Setter TargetName="Bd" Property="Background" Value="#F6F6F3"/>
          </Trigger>
          <Trigger Property="IsSelected" Value="True">
            <Setter TargetName="Bd" Property="Background" Value="#F1F0EB"/>
            <Setter TargetName="Bd" Property="BorderBrush" Value="#5A63F0"/>
          </Trigger>
        </ControlTemplate.Triggers>
      </ControlTemplate>
    </Setter.Value></Setter>
  </Style>
  <Style x:Key="Primary" TargetType="Button">
    <Setter Property="Foreground" Value="White"/>
    <Setter Property="Background" Value="#16181D"/>
    <Setter Property="Cursor" Value="Hand"/>
    <Setter Property="Template"><Setter.Value>
      <ControlTemplate TargetType="Button">
        <Border x:Name="B" Background="{TemplateBinding Background}" CornerRadius="6" Padding="16,11">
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
    <Setter Property="Template"><Setter.Value>
      <ControlTemplate TargetType="Button">
        <Border x:Name="B" Background="{TemplateBinding Background}" BorderBrush="#C9C7C0"
                BorderThickness="1" CornerRadius="6" Padding="16,10">
          <ContentPresenter HorizontalAlignment="Left" VerticalAlignment="Center"/>
        </Border>
        <ControlTemplate.Triggers>
          <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="B" Property="BorderBrush" Value="#16181D"/></Trigger>
          <Trigger Property="IsEnabled" Value="False"><Setter TargetName="B" Property="Opacity" Value="0.4"/></Trigger>
        </ControlTemplate.Triggers>
      </ControlTemplate>
    </Setter.Value></Setter>
  </Style>
</Window.Resources>
"""

WIN_OPEN = (u'<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" '
            u'xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" '
            u'Title="%s" Width="%d" Height="%d" MinWidth="%d" MinHeight="520" '
            u'WindowStartupLocation="CenterScreen" Background="#FAFAF8" '
            u'UseLayoutRounding="True" TextOptions.TextFormattingMode="Display">')

REPORT_XAML = WIN_OPEN % ("CrashDetector: Crash Report", 1240, 820, 980) + STYLES + u"""
<Grid>
  <Grid.ColumnDefinitions>
    <ColumnDefinition Width="310"/>
    <ColumnDefinition Width="*"/>
  </Grid.ColumnDefinitions>
  <Border Grid.Column="0" Background="White" BorderBrush="#E6E4DE" BorderThickness="0,0,1,0">
    <DockPanel>
      <StackPanel DockPanel.Dock="Top" Margin="20,20,20,14">
        <StackPanel Orientation="Horizontal">
          <Image x:Name="Logo" Width="26" Height="26" Margin="0,0,10,0"/>
          <TextBlock x:Name="Brand" Text="CrashDetector" FontSize="21" VerticalAlignment="Center" Foreground="#16181D"/>
        </StackPanel>
        <TextBlock x:Name="ListTitle" Text="Recent Revit sessions" FontSize="12" Foreground="#8A8880" Margin="0,20,0,0"/>
      </StackPanel>
      <TextBlock DockPanel.Dock="Bottom" x:Name="ListFoot" FontSize="11.5" Foreground="#8A8880"
                 TextWrapping="Wrap" Margin="20,10,20,16"/>
      <ListBox x:Name="Sessions" BorderThickness="0" Background="Transparent"
               ScrollViewer.HorizontalScrollBarVisibility="Disabled"/>
    </DockPanel>
  </Border>
  <ScrollViewer Grid.Column="1" VerticalScrollBarVisibility="Auto">
    <StackPanel x:Name="Detail" Margin="44,34,44,34"/>
  </ScrollViewer>
</Grid>
</Window>
"""

PREFLIGHT_XAML = WIN_OPEN % ("CrashDetector: Pre-flight check", 1000, 860, 760) + STYLES + u"""
<ScrollViewer VerticalScrollBarVisibility="Auto">
  <StackPanel Margin="44,30,44,30">
    <StackPanel Orientation="Horizontal">
      <Image x:Name="Logo" Width="22" Height="22" Margin="0,0,10,0"/>
      <TextBlock x:Name="Brand" Text="CrashDetector" FontSize="15" VerticalAlignment="Center" Foreground="#4A4943"/>
    </StackPanel>
    <StackPanel x:Name="Body"/>
  </StackPanel>
</ScrollViewer>
</Window>
"""

RESET_XAML = WIN_OPEN % ("CrashDetector: Reset Local Copy", 880, 780, 720) + STYLES + u"""
<DockPanel Margin="40,32,40,28">
  <StackPanel DockPanel.Dock="Top">
    <StackPanel Orientation="Horizontal">
      <Image x:Name="Logo" Width="22" Height="22" Margin="0,0,10,0"/>
      <TextBlock x:Name="Brand" Text="CrashDetector" FontSize="15" VerticalAlignment="Center" Foreground="#4A4943"/>
    </StackPanel>
    <TextBlock x:Name="Title1" FontSize="38" Margin="0,18,0,0" TextWrapping="Wrap"/>
    <TextBlock x:Name="Intro" FontSize="14" Foreground="#4A4943" TextWrapping="Wrap" Margin="0,8,0,18" MaxWidth="680" HorizontalAlignment="Left"/>
  </StackPanel>
  <StackPanel DockPanel.Dock="Bottom" Orientation="Horizontal" Margin="0,18,0,0">
    <Button x:Name="Go" Style="{StaticResource Primary}" Margin="0,0,10,0"/>
    <Button x:Name="Switch" Style="{StaticResource Secondary}" Margin="0,0,10,0"/>
    <Button x:Name="CloseBtn" Style="{StaticResource Secondary}" Content="Close"/>
  </StackPanel>
  <Border DockPanel.Dock="Bottom" x:Name="Panel" Background="White" BorderBrush="#E6E4DE" BorderThickness="1"
          CornerRadius="8" Padding="18,14" Margin="0,16,0,0">
    <StackPanel x:Name="PanelBody"/>
  </Border>
  <Border Background="White" BorderBrush="#E6E4DE" BorderThickness="1" CornerRadius="8">
    <ListBox x:Name="Models" BorderThickness="0" Background="Transparent" Margin="0,6"
             ScrollViewer.HorizontalScrollBarVisibility="Disabled"/>
  </Border>
</DockPanel>
</Window>
"""


class Base(forms.WPFWindow):
    def __init__(self, xaml):
        forms.WPFWindow.__init__(self, xaml, literal_string=True)
        self.f_body = font("CD Inter")
        self.f_bold = font("CD Inter SemiBold")
        self.f_head = font("CD Inter Tight Light")
        self.f_head2 = font("CD Inter Tight")
        self.f_mono = font("CD Geist Mono")
        self.FontFamily = self.f_body
        self.el("Brand").FontFamily = self.f_head2
        try:
            self.el("Logo").Source = bitmap(os.path.join(ART, "logo.png"))
        except Exception:   # noqa: BLE001
            pass

    def safe(self, handler):
        """Wrap a click or selection handler: an error is logged and shown,
        it never travels up into Revit."""
        def run(sender, args):
            try:
                handler(sender, args)
            except:   # noqa: E722 - .NET errors too
                import traceback
                from crashdetector.log import log
                log("Window action failed:\n%s" % traceback.format_exc())
                try:
                    forms.alert("That did not work. Details are in "
                                "%LOCALAPPDATA%\\CrashDetector\\log.txt.")
                except:   # noqa: E722
                    pass
        return run

    def el(self, name):
        return self.FindName(name)

    # small builders ---------------------------------------------------
    def text(self, value, size=14, color=INK, f=None, wrap=True, margin=None, maxw=None):
        t = TextBlock()
        t.Text = value or ""
        t.FontSize = size
        t.Foreground = brush(color)
        t.FontFamily = f or self.f_body
        if wrap:
            t.TextWrapping = TextWrapping.Wrap
        if margin:
            t.Margin = Thickness(*margin)
        if maxw:
            t.MaxWidth = maxw
            t.HorizontalAlignment = HorizontalAlignment.Left
        return t

    def pill(self, value, kind):
        fg, bg = {"bad": (BLUE, TINT), "ok": (BODY, SOFT)}.get(kind, (INK, SOFT))
        b = Border()
        b.Background = brush(bg)
        b.CornerRadius = CornerRadius(4)
        b.Padding = Thickness(7, 2, 7, 3)
        b.Child = self.text(value, 11.5, fg, wrap=False)
        b.HorizontalAlignment = HorizontalAlignment.Left
        return b

    def button(self, label, primary, on_click):
        b = Button()
        b.Style = self.FindResource("Primary" if primary else "Secondary")
        b.Content = self.text(label, 13.5, "#FFFFFF" if primary else INK)
        b.Margin = Thickness(0, 0, 0, 8)
        b.HorizontalAlignment = HorizontalAlignment.Stretch
        b.Click += self.safe(lambda s, e: on_click())
        return b

    def section(self, title):
        return self.text(title, 13, INK, self.f_bold, margin=(0, 0, 0, 10))

    def _drawing(self, art):
        name, w, h, roofs = ART_INFO.get(art["kind"], ART_INFO["ok"])
        scale = 0.78 if art["kind"] == "twin" else 0.86
        top = 58
        cv = Canvas()
        cv.Width = w * scale
        cv.Height = h * scale + top
        cv.ClipToBounds = False
        try:
            img = Image()
            img.Source = bitmap(os.path.join(ART, name))
            img.Width, img.Height = w * scale, h * scale
            img.Stretch = Stretch.Uniform
            Canvas.SetTop(img, top)
            cv.Children.Add(img)
        except Exception:   # noqa: BLE001 - a missing picture must not stop the report
            pass
        labels = [(art.get("host"), art.get("host_note"), PENCIL, BODY)]
        if art["kind"] == "twin":
            labels.append((art.get("link"), art.get("link_note"), BLUE, BLUE))
        elif art["kind"] == "broken":
            labels = [(art.get("host"), art.get("host_note"), BLUE, BLUE)]
        for i, (title, note, edge, notecol) in enumerate(labels):
            x, y = roofs[min(i, len(roofs) - 1)]
            x, y = x * scale, y * scale + top
            ln = Line()
            ln.X1, ln.Y1, ln.X2, ln.Y2 = x, 44, x, y - 6
            ln.Stroke = brush(edge)
            ln.StrokeThickness = 0.8
            cv.Children.Add(ln)
            box = Border()
            box.Background = brush("#FFFFFF")
            box.BorderBrush = brush("#C9C7C0" if edge == PENCIL else BLUE)
            box.BorderThickness = Thickness(1)
            box.CornerRadius = CornerRadius(6)
            box.Padding = Thickness(9, 6, 9, 6)
            sp = StackPanel()
            sp.Children.Add(self.text(title, 12, INK, wrap=False))
            sp.Children.Add(self.text(note, 12, notecol, wrap=False))
            box.Child = sp
            box.Measure(Size(10000, 10000))
            bw = box.DesiredSize.Width
            share = 0.5 if len(labels) == 1 else (0.85 if i == 0 else 0.15)
            Canvas.SetLeft(box, max(0, x - bw * share))
            Canvas.SetTop(box, 0)
            cv.Children.Add(box)
        cv.VerticalAlignment = VerticalAlignment.Top
        return cv


# ===================================================================== report

class ReportWindow(Base):
    """Session list on the left, the chosen report on the right."""

    def __init__(self, rows, enrich=None, on_action=None, foot=""):
        Base.__init__(self, REPORT_XAML)
        self.rows = rows
        self.enrich = enrich
        self.on_action = on_action
        self.cache = {}
        lst = self.el("Sessions")
        self.el("ListFoot").Text = foot
        for row in rows:
            lst.Items.Add(self._card(row))
        lst.SelectionChanged += self.safe(self._picked)
        first = 0
        for i, row in enumerate(rows):          # open on the newest problem
            if row["verdict"] is not None:
                first = i
                break
        if rows:
            lst.SelectedIndex = first
        else:
            self._empty()

    def _card(self, row):
        c = view.card(row)
        sp = StackPanel()
        sp.Children.Add(self.text(c["title"], 13.5, INK, self.f_bold, wrap=False))
        line = StackPanel()
        line.Orientation = Orientation.Horizontal
        line.Margin = Thickness(0, 5, 0, 4)
        line.Children.Add(self.pill(c["status"], c["kind"]))
        line.Children.Add(self.text(c["when"], 12, BODY, margin=(8, 2, 0, 0), wrap=False))
        sp.Children.Add(line)
        sp.Children.Add(self.text(c["sub"], 11.5, PENCIL, wrap=False))
        item = ListBoxItem()
        item.Content = sp
        return item

    def _empty(self):
        d = self.el("Detail")
        d.Children.Add(self.text("No Revit journals found.", 34, INK, self.f_head))
        d.Children.Add(self.text("Revit writes one journal per session. Open and close Revit once, "
                                 "then try again.", 14, BODY, margin=(0, 10, 0, 0), maxw=560))

    def _picked(self, sender, args):
        i = self.el("Sessions").SelectedIndex
        if i < 0:
            return
        row = self.rows[i]
        if i not in self.cache and self.enrich is not None:
            try:
                row = self.enrich(row)
            except Exception:   # noqa: BLE001 - the plain verdict is still fine
                pass
            self.rows[i] = row
        self.cache[i] = True
        self.show_row(row)

    # ---------------------------------------------------------------- detail
    def show_row(self, row):
        d = view.detail(row)
        host = self.el("Detail")
        host.Children.Clear()

        top = Grid()
        top.ColumnDefinitions.Add(ColumnDefinition())
        cd = ColumnDefinition()
        cd.Width = GridLength.Auto
        top.ColumnDefinitions.Add(cd)
        left = StackPanel()
        left.Children.Add(self.text(d["meta"], 12.5, PENCIL))
        h = TextBlock()
        h.FontFamily = self.f_head
        h.FontSize = 40
        h.LineHeight = 44
        h.TextWrapping = TextWrapping.Wrap
        h.Margin = Thickness(0, 14, 24, 0)
        r1 = Run(d["headline"] + " ")
        r1.Foreground = brush(INK)
        r2 = Run(d["headline_grey"])
        r2.Foreground = brush(PENCIL)
        h.Inlines.Add(r1)
        h.Inlines.Add(r2)
        left.Children.Add(h)
        if d["confidence"]:
            conf = StackPanel()
            conf.Orientation = Orientation.Horizontal
            conf.Margin = Thickness(0, 18, 0, 0)
            conf.Children.Add(self.text(d["confidence"], 26, BLUE, self.f_head2, wrap=False))
            note = self.text(d["confidence_note"], 13, BODY, margin=(10, 0, 0, 0), maxw=230)
            note.VerticalAlignment = VerticalAlignment.Center
            conf.Children.Add(note)
            left.Children.Add(conf)
        if d["cause"]:
            left.Children.Add(self.text(d["cause"], 14, BODY, margin=(0, 16, 24, 0), maxw=560))
        top.Children.Add(left)
        drawing = self._drawing(d["art"])
        Grid.SetColumn(drawing, 1)
        top.Children.Add(drawing)
        host.Children.Add(top)

        cols = Grid()
        cols.Margin = Thickness(0, 26, 0, 0)
        for w in (1.0, 1.0, 0.9):
            c = ColumnDefinition()
            c.Width = GridLength(w, GridUnitType.Star)
            cols.ColumnDefinitions.Add(c)
        a = StackPanel()
        a.Margin = Thickness(0, 0, 28, 0)
        a.Children.Add(self.section("What happened"))
        for t, txt in d["happened"]:
            g = Grid()
            g.Margin = Thickness(0, 0, 0, 8)
            c0 = ColumnDefinition()
            c0.Width = GridLength(74)
            g.ColumnDefinitions.Add(c0)
            g.ColumnDefinitions.Add(ColumnDefinition())
            g.Children.Add(self.text(t, 12, PENCIL, self.f_mono, wrap=False, margin=(0, 2, 0, 0)))
            tx = self.text(txt, 13.5, INK)
            Grid.SetColumn(tx, 1)
            g.Children.Add(tx)
            a.Children.Add(g)
        b = StackPanel()
        b.Margin = Thickness(0, 0, 28, 0)
        b.Children.Add(self.section("What to do"))
        if not d["todo"]:
            b.Children.Add(self.text("Nothing. This session ended normally.", 13.5, BODY))
        for i, t in enumerate(d["todo"]):
            b.Children.Add(self.text("%d.  %s" % (i + 1, t), 13.5, INK, margin=(0, 0, 0, 8)))
        c = StackPanel()
        c.Children.Add(self.section("Do it now"))
        for i, act in enumerate(d["actions"]):
            c.Children.Add(self.button(act["label"], i == 0 and act["id"] == "reset",
                                       (lambda act=act: self._act(act, row))))
        for i, col in enumerate((a, b, c)):
            Grid.SetColumn(col, i)
            cols.Children.Add(col)
        host.Children.Add(cols)

        if d["evidence"]:
            box = Border()
            box.Background = brush("#F5F5F2")
            box.BorderBrush = brush(LINE)
            box.BorderThickness = Thickness(1)
            box.CornerRadius = CornerRadius(8)
            box.Padding = Thickness(18, 14, 18, 12)
            box.Margin = Thickness(0, 22, 0, 0)
            ev = StackPanel()
            ev.Children.Add(self.text("Journal lines this is based on", 12, PENCIL, margin=(0, 0, 0, 8)))
            for where, txt in d["evidence"]:
                g = Grid()
                g.Margin = Thickness(0, 0, 0, 6)
                c0 = ColumnDefinition()
                c0.Width = GridLength(86)
                g.ColumnDefinitions.Add(c0)
                g.ColumnDefinitions.Add(ColumnDefinition())
                g.Children.Add(self.text(where, 12, PENCIL, self.f_mono, wrap=False))
                tx = self.text(txt, 12, INK, self.f_mono)
                Grid.SetColumn(tx, 1)
                g.Children.Add(tx)
                ev.Children.Add(g)
            box.Child = ev
            host.Children.Add(box)
        if d["other"]:
            host.Children.Add(self.text("Weaker signals: " + d["other"], 12.5, PENCIL, margin=(0, 12, 0, 0)))
        host.Children.Add(self.text(
            "Verdicts come from Revit's own journal, matched against known patterns. "
            "Check the lines above before you act.", 12, PENCIL, margin=(0, 14, 0, 0)))

    def _act(self, act, row):
        if act["id"] == "copy":
            try:
                Clipboard.SetText(view.plain_text(row))
            except Exception:   # noqa: BLE001
                pass
            return
        if self.on_action:
            self.on_action(act, row, self)


# ====================================================================== reset

class ResetWindow(Base):
    """Pick a cached cloud model and move its local copy to a backup folder.

    flow: object with choices(), plan(choice), is_open(choice), run(choice, folder, moves),
    backups(), undo(card). Returns plain values or raises; this window shows the result."""

    def __init__(self, flow, preselect_guid=None, undo_mode=False):
        Base.__init__(self, RESET_XAML)
        self.flow = flow
        self.mode = None
        self.el("Title1").FontFamily = self.f_head
        self.el("CloseBtn").Click += self.safe(lambda s, e: self.Close())
        self.el("Go").Click += self.safe(lambda s, e: self._go())
        self.el("Switch").Click += self.safe(lambda s, e: self._load("undo" if self.mode == "reset" else "reset"))
        self.el("Models").SelectionChanged += self.safe(lambda s, e: self._picked())
        self.preselect = (preselect_guid or "").lower()
        self._load("undo" if undo_mode else "reset")

    def _title(self, black, grey):
        t = self.el("Title1")
        t.Inlines.Clear()
        r1 = Run(black + " ")
        r1.Foreground = brush(INK)
        r2 = Run(grey)
        r2.Foreground = brush(PENCIL)
        t.Inlines.Add(r1)
        t.Inlines.Add(r2)

    def _button_text(self, name, value, primary):
        self.el(name).Content = self.text(value, 13.5, "#FFFFFF" if primary else INK, wrap=False)

    def _load(self, mode):
        self.mode = mode
        lst = self.el("Models")
        lst.Items.Clear()
        self.state = None
        if mode == "reset":
            self._title("Reset Local Copy.", "Get a fresh copy from ACC.")
            self.el("Intro").Text = (
                "For a cloud model that says it is corrupt only on your computer. The local copy "
                "moves to a backup folder, nothing is deleted, and Revit downloads a fresh copy "
                "the next time you open the model.")
            self._button_text("Go", "Move to backup", True)
            self._button_text("Switch", "Undo an earlier reset", False)
            self.items = self.flow.choices()
            for c in self.items:
                lst.Items.Add(self._model_card(c.card))
        else:
            self._title("Undo a reset.", "Put an old local copy back.")
            self.el("Intro").Text = ("Only works if Revit has not made a new local copy since. "
                                     "CrashDetector never overwrites a fresh copy.")
            self._button_text("Go", "Put it back", True)
            self._button_text("Switch", "Back to models", False)
            self.items = self.flow.backups()
            for c in self.items:
                lst.Items.Add(self._model_card({"title": c["title"], "sub": c["sub"],
                                                "damaged": False, "badge": "", "is_link": False}))
        self.el("Go").IsEnabled = False
        if not self.items:
            self._panel([("Nothing here." if mode == "undo" else
                          "No cloud models found in your Revit cache for this version.", BODY)])
            return
        pick = 0
        if mode == "reset" and self.preselect:
            for i, c in enumerate(self.items):
                if c.guid.lower() == self.preselect:
                    pick = i
        lst.SelectedIndex = pick

    def _model_card(self, c):
        sp = StackPanel()
        row = StackPanel()
        row.Orientation = Orientation.Horizontal
        row.Children.Add(self.text(c["title"], 14, INK, self.f_bold, wrap=False))
        if c.get("is_link"):
            row.Children.Add(self.text("link", 11.5, PENCIL, self.f_mono, wrap=False, margin=(8, 2, 0, 0)))
        if c.get("damaged"):
            p = self.pill(c["badge"], "bad")
            p.Margin = Thickness(10, 0, 0, 0)
            row.Children.Add(p)
        sp.Children.Add(row)
        sp.Children.Add(self.text(c["sub"], 12, BODY, margin=(0, 4, 0, 0), wrap=False))
        item = ListBoxItem()
        item.Content = sp
        return item

    def _panel(self, lines):
        body = self.el("PanelBody")
        body.Children.Clear()
        for value, color in lines:
            mono = color == "mono"
            body.Children.Add(self.text(value, 12 if mono else 13.5, INK if mono else color,
                                        self.f_mono if mono else None, margin=(0, 0, 0, 6)))

    def _picked(self):
        i = self.el("Models").SelectedIndex
        if i < 0 or i >= len(self.items):
            return
        if self.mode == "undo":
            c = self.items[i]
            self.state = c
            self._panel([("Put the old local copy of %s back into the Revit cache." % c["title"], INK),
                         (c["folder"], "mono")])
            self.el("Go").IsEnabled = True
            return
        c = self.items[i]
        folder, moves, listing = self.flow.plan(c)
        self.state = (c, folder, moves)
        lines = [("These move to a backup folder. Nothing is deleted.", INK)]
        lines += [(x, "mono") for x in listing]
        lines += [("Backup: " + folder, "mono"),
                  ("Changes you had not synced stay in the backup, but they will not be in "
                   "the model you open next.", BODY)]
        is_open = self.flow.is_open(c)
        if is_open:
            lines.append(("%s is open in Revit right now. Close it first, then come back." %
                          c.model["name"], BLUE))
        self._panel(lines)
        self.el("Go").IsEnabled = not is_open

    def _go(self):
        if self.state is None:
            return
        try:
            if self.mode == "undo":
                self.flow.undo(self.state)
                msg = [("Done. The old local copy of %s is back." % self.state["title"], INK)]
            else:
                c, folder, moves = self.state
                self.flow.run(c, folder, moves)
                msg = [("Done. Your local copy of %s is in the backup folder." % c.model["name"], INK),
                       (folder, "mono"),
                       ("Now open the model again from Autodesk Docs. Revit downloads a fresh "
                        "copy, which can take a few minutes.", BODY)]
        except Exception as err:   # noqa: BLE001
            self._panel([("Nothing was changed: %s" % err, BLUE),
                         ("Close the model in every Revit window, or restart Revit, and try again.", BODY)])
            return
        self.el("Go").IsEnabled = False
        self._panel(msg)


RESTORE_XAML = RESET_XAML.replace("Reset Local Copy", "Restore Points")


class RestoreWindow(Base):
    """List restore points and restore one as a NEW file.

    items: snapshots (dicts from crashdetector.snapshots), already sorted.
    on_restore(snap) -> new file path (raises on error).
    After closing, self.result is ("open", path) or None."""

    def __init__(self, items, model, on_restore):
        Base.__init__(self, RESTORE_XAML)
        self.items = items
        self.on_restore = on_restore
        self.result = None
        self.restored = None
        self.el("Title1").FontFamily = self.f_head
        t = self.el("Title1")
        r1 = Run("Restore Points. ")
        r1.Foreground = brush(INK)
        r2 = Run("Go back to a copy from earlier.")
        r2.Foreground = brush(PENCIL)
        t.Inlines.Add(r1)
        t.Inlines.Add(r2)
        self.el("Intro").Text = view.restore_intro(len(items), model)
        self.el("Go").Content = self.text("Restore as a new file", 13.5, "#FFFFFF", wrap=False)
        self.el("Switch").Content = self.text("Show in folder", 13.5, INK, wrap=False)
        self.el("CloseBtn").Click += self.safe(lambda s, e: self.Close())
        self.el("Go").Click += self.safe(lambda s, e: self._go())
        self.el("Switch").Click += self.safe(lambda s, e: self._second())
        lst = self.el("Models")
        lst.SelectionChanged += self.safe(lambda s, e: self._picked())
        for s in items:
            lst.Items.Add(self._card(view.restore_card(s)))
        self.el("Go").IsEnabled = False
        self.el("Switch").IsEnabled = False
        if items:
            lst.SelectedIndex = 0
        else:
            self._panel([("Save or sync a model and the first one appears here.", BODY)])

    def _card(self, c):
        sp = StackPanel()
        row = StackPanel()
        row.Orientation = Orientation.Horizontal
        row.Children.Add(self.text(c["title"], 14, INK, self.f_bold, wrap=False))
        row.Children.Add(self.text(c["model"], 12, PENCIL, self.f_mono, wrap=False, margin=(10, 2, 0, 0)))
        if c["badge"]:
            p = self.pill(c["badge"], "bad")
            p.Margin = Thickness(10, 0, 0, 0)
            row.Children.Add(p)
        sp.Children.Add(row)
        sp.Children.Add(self.text(c["sub"], 12, BODY, margin=(0, 4, 0, 0), wrap=False))
        item = ListBoxItem()
        item.Content = sp
        return item

    def _panel(self, lines):
        body = self.el("PanelBody")
        body.Children.Clear()
        for value, color in lines:
            mono = color == "mono"
            body.Children.Add(self.text(value, 12 if mono else 13.5, INK if mono else color,
                                        self.f_mono if mono else None, margin=(0, 0, 0, 6)))

    def _current(self):
        i = self.el("Models").SelectedIndex
        return self.items[i] if 0 <= i < len(self.items) else None

    def _picked(self):
        s = self._current()
        if s is None:
            return
        self.restored = None
        self.el("Switch").Content = self.text("Show in folder", 13.5, INK, wrap=False)
        self.el("Switch").IsEnabled = True
        self.el("Go").IsEnabled = True
        lines = [("Restores %s as it was on %s." % (s["model"], view.nice_time(s["taken"])), INK),
                 (s["path"], "mono"),
                 ("Changes made after this moment are not in the restored copy. "
                  "Your current model stays as it is.", BODY)]
        self._panel(lines)

    def _go(self):
        s = self._current()
        if s is None:
            return
        try:
            path = self.on_restore(s)
        except Exception as err:   # noqa: BLE001
            self._panel([("Nothing was restored: %s" % err, BLUE)])
            return
        self.restored = path
        self.el("Go").IsEnabled = False
        self.el("Switch").Content = self.text("Open restored copy", 13.5, INK, wrap=False)
        self._panel([("Done. Restored as a new file:", INK), (path, "mono"),
                     ("Open it to check it, then copy what you need into your model. A model "
                      "shared with others opens detached, so it cannot overwrite the central model.",
                      BODY)])

    def _second(self):
        if self.restored:
            self.result = ("open", self.restored)
        else:
            s = self._current()
            if s is None:
                return
            try:
                import subprocess
                subprocess.Popen(["explorer", "/select,", s["path"]])
            except Exception as err:   # noqa: BLE001
                self._panel([("Could not open the folder: %s" % err, BLUE), (s["path"], "mono")])
            return
        self.Close()


SETTINGS_XAML = WIN_OPEN % ("CrashDetector: Settings", 760, 820, 640) + STYLES + u"""
<DockPanel Margin="40,32,40,28">
  <StackPanel DockPanel.Dock="Top">
    <StackPanel Orientation="Horizontal">
      <Image x:Name="Logo" Width="22" Height="22" Margin="0,0,10,0"/>
      <TextBlock x:Name="Brand" Text="CrashDetector" FontSize="15" VerticalAlignment="Center" Foreground="#4A4943"/>
    </StackPanel>
    <TextBlock x:Name="Title1" FontSize="38" Margin="0,18,0,18" TextWrapping="Wrap"/>
  </StackPanel>
  <StackPanel DockPanel.Dock="Bottom">
    <TextBlock x:Name="Status" FontSize="13" Foreground="#4A4943" TextWrapping="Wrap" Margin="0,14,0,0"/>
    <StackPanel Orientation="Horizontal" Margin="0,14,0,0">
      <Button x:Name="Go" Style="{StaticResource Primary}" Margin="0,0,10,0"/>
      <Button x:Name="Defaults" Style="{StaticResource Secondary}" Margin="0,0,10,0"/>
      <Button x:Name="Folder" Style="{StaticResource Secondary}" Margin="0,0,10,0"/>
      <Button x:Name="CloseBtn" Style="{StaticResource Secondary}" Content="Close"/>
    </StackPanel>
  </StackPanel>
  <ScrollViewer VerticalScrollBarVisibility="Auto">
    <StackPanel x:Name="Body"/>
  </ScrollViewer>
</DockPanel>
</Window>
"""


class SettingsWindow(Base):
    """Edit settings.json. options: crashdetector.options; usage: a short line
    about the space restore points use now; folder: the snapshot folder."""

    def __init__(self, options, app_dir, usage, folder):
        from System.Windows.Controls import TextBox, CheckBox
        Base.__init__(self, SETTINGS_XAML)
        self.o = options
        self.app_dir = app_dir
        self.folder = folder
        self.inputs = {}
        self.errors = {}
        t = self.el("Title1")
        t.FontFamily = self.f_head
        r1 = Run("Settings. ")
        r1.Foreground = brush(INK)
        r2 = Run("Raise the limits if you have room.")
        r2.Foreground = brush(PENCIL)
        t.Inlines.Add(r1)
        t.Inlines.Add(r2)
        for name, label, primary in (("Go", "Save", True), ("Defaults", "Back to defaults", False),
                                     ("Folder", "Open restore points folder", False)):
            self.el(name).Content = self.text(label, 13.5, "#FFFFFF" if primary else INK, wrap=False)
        self.el("Go").Click += self.safe(lambda s, e: self._save())
        self.el("Defaults").Click += self.safe(lambda s, e: self._fill(self._defaults()))
        self.el("Folder").Click += self.safe(lambda s, e: self._open_folder())
        self.el("CloseBtn").Click += self.safe(lambda s, e: self.Close())
        body = self.el("Body")
        values = options.load(app_dir)
        for sec, title in options.SECTIONS:
            card = Border()
            card.Background = brush("#FFFFFF")
            card.BorderBrush = brush(LINE)
            card.BorderThickness = Thickness(1)
            card.CornerRadius = CornerRadius(8)
            card.Padding = Thickness(20, 16, 20, 8)
            card.Margin = Thickness(0, 0, 0, 14)
            sp = StackPanel()
            sp.Children.Add(self.section(title))
            if sec == "restore_points" and usage:
                sp.Children.Add(self.text(usage, 12.5, BODY, margin=(0, -4, 0, 12)))
            for f in options.FIELDS:
                if f[0] != sec:
                    continue
                _, key, label, help_, kind, _, _ = f
                g = Grid()
                g.Margin = Thickness(0, 0, 0, 12)
                c1 = ColumnDefinition()
                c1.Width = GridLength(1, GridUnitType.Star)
                c2 = ColumnDefinition()
                c2.Width = GridLength(110)
                g.ColumnDefinitions.Add(c1)
                g.ColumnDefinitions.Add(c2)
                left = StackPanel()
                left.Children.Add(self.text(label, 13.5, INK))
                if help_:
                    left.Children.Add(self.text(help_, 12, PENCIL, margin=(0, 2, 12, 0)))
                err = self.text("", 12, BLUE, margin=(0, 2, 0, 0))
                left.Children.Add(err)
                Grid.SetColumn(left, 0)
                g.Children.Add(left)
                if kind == "bool":
                    box = CheckBox()
                    box.HorizontalAlignment = HorizontalAlignment.Right
                else:
                    box = TextBox()
                    box.FontFamily = self.f_mono
                    box.FontSize = 13
                    box.Padding = Thickness(6, 4, 6, 4)
                    box.Width = 96
                    box.HorizontalAlignment = HorizontalAlignment.Right
                box.VerticalAlignment = VerticalAlignment.Top
                Grid.SetColumn(box, 1)
                g.Children.Add(box)
                self.inputs[(sec, key)] = (kind, box)
                self.errors[(sec, key)] = err
                sp.Children.Add(g)
            card.Child = sp
            body.Children.Add(card)
        self._fill(values)

    def _defaults(self):
        d = self.o.defaults()
        return dict(((f[0], f[1]), d[f[0]].get(f[1])) for f in self.o.FIELDS)

    def _fill(self, values):
        for k, (kind, box) in self.inputs.items():
            v = values.get(k)
            if kind == "bool":
                box.IsChecked = bool(v)
            else:
                box.Text = self.o.text(v)
            self.errors[k].Text = ""
        self.el("Status").Text = ""

    def _save(self):
        texts = {}
        for k, (kind, box) in self.inputs.items():
            texts[k] = bool(box.IsChecked) if kind == "bool" else box.Text
        values, errors = self.o.parse(texts)
        for k, err in self.errors.items():
            err.Text = errors.get(k, "")
        if errors:
            self.el("Status").Text = "Nothing was saved. Fix the fields marked in blue."
            return
        self.o.save(self.app_dir, values)
        self.el("Status").Text = "Saved. New limits apply from the next save or sync."

    def _open_folder(self):
        import subprocess
        if not os.path.isdir(self.folder):
            os.makedirs(self.folder)
        subprocess.Popen(["explorer", self.folder])


# ================================================================== pre-flight

STATUS_WORDS = {"risk": ("Fix first", "bad"), "warn": ("Keep an eye on", "warn"), "ok": ("Fine", "ok")}


class PreflightWindow(Base):
    """The result of preflight.run, one card per check, worst first.

    Stays open while you work (modeless). on_action(act, window) and
    on_rerun(window) only queue work for Revit; the window shows what happened
    through note(text) and load(result, checked_at)."""

    def __init__(self, result, on_action=None, on_rerun=None, checked_at=""):
        Base.__init__(self, PREFLIGHT_XAML)
        self.on_action = on_action
        self.on_rerun = on_rerun
        self.load(result, checked_at)

    def note(self, text, color=None):
        try:
            self.status.Text = text or ""
            self.status.Foreground = brush(color or BLUE)
        except Exception:   # noqa: BLE001
            pass

    def load(self, result, checked_at=""):
        body = self.el("Body")
        body.Children.Clear()
        bar = Grid()
        bar.Margin = Thickness(0, 14, 0, 0)
        bar.ColumnDefinitions.Add(ColumnDefinition())
        c2 = ColumnDefinition()
        c2.Width = GridLength.Auto
        bar.ColumnDefinitions.Add(c2)
        info = StackPanel()
        info.Children.Add(self.text(result.get("label", "Pre-flight check") +
                                    ((", checked " + checked_at) if checked_at else ""), 12.5, PENCIL))
        self.status = self.text("", 12.5, BLUE, margin=(0, 4, 0, 0))
        info.Children.Add(self.status)
        bar.Children.Add(info)
        if self.on_rerun:
            again = self.button("Run again", False, lambda: self.on_rerun(self))
            again.HorizontalAlignment = HorizontalAlignment.Right
            again.VerticalAlignment = VerticalAlignment.Top
            Grid.SetColumn(again, 1)
            bar.Children.Add(again)
        body.Children.Add(bar)
        top = Grid()
        top.ColumnDefinitions.Add(ColumnDefinition())
        cd = ColumnDefinition()
        cd.Width = GridLength.Auto
        top.ColumnDefinitions.Add(cd)
        left = StackPanel()
        h = TextBlock()
        h.FontFamily = self.f_head
        h.FontSize = 40
        h.LineHeight = 44
        h.TextWrapping = TextWrapping.Wrap
        h.Margin = Thickness(0, 10, 24, 0)
        r1 = Run(result["headline"] + " ")
        r1.Foreground = brush(INK)
        r2 = Run(result["headline_grey"])
        r2.Foreground = brush(PENCIL)
        h.Inlines.Add(r1)
        h.Inlines.Add(r2)
        left.Children.Add(h)
        top.Children.Add(left)
        art = {"kind": "broken" if result["status"] == "risk" else "ok",
               "host": result.get("model") or "Open model",
               "host_note": result.get("host_note") or
               {"risk": "At risk", "warn": "Mostly fine"}.get(result["status"], "Ready")}
        drawing = self._drawing(art)
        Grid.SetColumn(drawing, 1)
        top.Children.Add(drawing)
        body.Children.Add(top)
        for c in result["checks"]:
            body.Children.Add(self._card(c))
        body.Children.Add(self.text(result.get("footer") or (
            "This lowers the risk of a crash. It cannot rule one out. Every finding comes from "
            "your own Revit journals, this PC and the open model; nothing is sent anywhere. "
            "This window stays open while you work; close it when you are done."),
            12, PENCIL, margin=(0, 16, 0, 0)))

    def _card(self, c):
        word, kind = STATUS_WORDS.get(c["status"], ("", "ok"))
        word = c.get("pill") or word
        box = Border()
        box.Background = brush("#FFFFFF")
        box.BorderBrush = brush(BLUE if c["status"] == "risk" else LINE)
        box.BorderThickness = Thickness(1)
        box.CornerRadius = CornerRadius(8)
        box.Padding = Thickness(20, 16, 20, 14)
        box.Margin = Thickness(0, 14, 0, 0)
        sp = StackPanel()
        head = StackPanel()
        head.Orientation = Orientation.Horizontal
        head.Children.Add(self.pill(word, kind))
        head.Children.Add(self.text(c["title"], 15, INK, self.f_bold, wrap=False, margin=(10, 1, 0, 0)))
        sp.Children.Add(head)
        if c["detail"]:
            sp.Children.Add(self.text(c["detail"], 13.5, INK, margin=(0, 10, 0, 0), maxw=820))
        if c["fix"] and c["status"] != "ok":
            sp.Children.Add(self.text(c["fix"], 13.5, BODY, margin=(0, 6, 0, 0), maxw=820))
        if c["actions"]:
            row = WrapPanel()
            row.Margin = Thickness(0, 12, 0, 0)
            for i, act in enumerate(c["actions"]):
                b = self.button(act["label"], i == 0 and c["status"] == "risk",
                                (lambda act=act: self.on_action and self.on_action(act, self)))
                b.HorizontalAlignment = HorizontalAlignment.Left
                b.Margin = Thickness(0, 0, 8, 8)
                row.Children.Add(b)
            sp.Children.Add(row)
        for where, txt in c["evidence"]:
            g = Grid()
            g.Margin = Thickness(0, 6, 0, 0)
            c0 = ColumnDefinition()
            c0.Width = GridLength(170)
            g.ColumnDefinitions.Add(c0)
            g.ColumnDefinitions.Add(ColumnDefinition())
            g.Children.Add(self.text(where, 11.5, PENCIL, self.f_mono, wrap=False))
            tx = self.text(txt, 11.5, BODY, self.f_mono)
            Grid.SetColumn(tx, 1)
            g.Children.Add(tx)
            sp.Children.Add(g)
        box.Child = sp
        return box


# ====================================================================== open safely

SAFE_XAML = RESET_XAML.replace("Reset Local Copy", "Open Safely")


class OpenSafelyWindow(Base):
    """Pick a model and how to open it with as little loaded as possible.

    cands: from crashdetector.safeopen.candidates. first: one of them to pick.
    After closing, self.result is (candidate, options) or None."""

    def __init__(self, cands, first=None):
        from crashdetector import safeopen
        Base.__init__(self, SAFE_XAML)
        self.so = safeopen
        self.cands = list(cands)
        self.opts = {}
        self.result = None
        t = self.el("Title1")
        t.FontFamily = self.f_head
        r1 = Run("Open safely. ")
        r1.Foreground = brush(INK)
        r2 = Run("Load as little as possible.")
        r2.Foreground = brush(PENCIL)
        t.Inlines.Add(r1)
        t.Inlines.Add(r2)
        self.el("Intro").Text = (
            "For a model that keeps crashing. A file is copied first and only the copy opens, "
            "with links off and worksets closed. A cloud model opens detached. "
            "Your model is never changed.")
        self.el("Go").Content = self.text("Open safely", 13.5, "#FFFFFF", wrap=False)
        self.el("Switch").Content = self.text("Browse for a file...", 13.5, INK, wrap=False)
        self.el("CloseBtn").Click += self.safe(lambda s, e: self.Close())
        self.el("Go").Click += self.safe(lambda s, e: self._go())
        self.el("Switch").Click += self.safe(lambda s, e: self._browse())
        lst = self.el("Models")
        lst.SelectionChanged += self.safe(lambda s, e: self._picked())
        for c in self.cands:
            lst.Items.Add(self._card(safeopen.card(c)))
        self.el("Go").IsEnabled = False
        if self.cands:
            lst.SelectedIndex = self.cands.index(first) if first in self.cands else 0
        else:
            self._panel_text("No models in the recent journals. Use Browse for a file.")

    def _card(self, c):
        sp = StackPanel()
        row = StackPanel()
        row.Orientation = Orientation.Horizontal
        row.Children.Add(self.text(c["title"], 14, INK, self.f_bold, wrap=False))
        if c["badge"]:
            p = self.pill(c["badge"], "bad")
            p.Margin = Thickness(10, 0, 0, 0)
            row.Children.Add(p)
        sp.Children.Add(row)
        sp.Children.Add(self.text(c["sub"], 12, BODY, margin=(0, 4, 0, 0), wrap=False))
        item = ListBoxItem()
        item.Content = sp
        return item

    def _current(self):
        i = self.el("Models").SelectedIndex
        return self.cands[i] if 0 <= i < len(self.cands) else None

    def _panel_text(self, value, color=BODY):
        body = self.el("PanelBody")
        body.Children.Clear()
        body.Children.Add(self.text(value, 13.5, color))

    def _picked(self):
        c = self._current()
        if c is None:
            return
        self._show(c)

    def _show(self, c):
        from System.Windows.Controls import CheckBox
        so = self.so
        body = self.el("PanelBody")
        body.Children.Clear()
        body.Children.Add(self.text(so.why(c), 13.5, INK, margin=(0, 0, 0, 6)))
        if c.get("path"):
            body.Children.Add(self.text(c["path"], 12, INK, self.f_mono, margin=(0, 0, 0, 10)))
        stop = so.blocker(c)
        self.el("Go").IsEnabled = not stop
        if stop:
            body.Children.Add(self.text(stop, 13.5, BLUE))
            return
        opts = self.opts.setdefault(c["key"], so.default_options(c))
        boxes = WrapPanel()
        boxes.Margin = Thickness(0, 0, 0, 10)
        for key, label in (("close_worksets", "Close all worksets"),
                           ("unload_links", "Switch links off"),
                           ("audit", "Audit")):
            cb = CheckBox()
            cb.Content = self.text(label, 13, INK, wrap=False)
            cb.IsChecked = bool(opts.get(key))
            cb.Margin = Thickness(0, 0, 22, 0)
            if key == "unload_links" and c["kind"] == "cloud":
                cb.IsEnabled = False
                cb.ToolTip = "Cloud links can't be switched off before opening. Closed worksets keep links on their own worksets from loading."

            def flip(s, e, key=key, cb=cb, c=c):
                self.opts[c["key"]][key] = bool(cb.IsChecked)
                self._show(c)
            cb.Click += self.safe(flip)
            boxes.Children.Add(cb)
        body.Children.Add(boxes)
        for i, line in enumerate(so.steps(c, opts)):
            body.Children.Add(self.text("%d.  %s" % (i + 1, line), 13, BODY, margin=(0, 0, 0, 5)))

    def _browse(self):
        path = forms.pick_file(file_ext="rvt")
        if not path:
            return
        c = self.so.browse_candidate(path)
        for i, old in enumerate(self.cands):
            if old["key"] == c["key"]:
                self.el("Models").SelectedIndex = i
                return
        self.cands.insert(0, c)
        self.el("Models").Items.Insert(0, self._card(self.so.card(c)))
        self.el("Models").SelectedIndex = 0

    def _go(self):
        c = self._current()
        if c is None or self.so.blocker(c):
            return
        self.result = (c, dict(self.opts.setdefault(c["key"], self.so.default_options(c))))
        self.Close()


class SpeedWindow(PreflightWindow):
    """Speed Check: same layout as Pre-flight, its own title. Opened as a
    dialog; on_action(act, window) may close it (self.after) for steps that
    need Revit, like opening a view."""

    def __init__(self, result, on_action=None, on_rerun=None, checked_at=""):
        PreflightWindow.__init__(self, result, on_action, on_rerun, checked_at)
        self.Title = "CrashDetector: Speed Check"
        self.after = None
