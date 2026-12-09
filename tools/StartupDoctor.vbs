' CrashDetector Startup Doctor: opens its window with no console.
' Double-click this file, or use the desktop shortcut the window can make.
' Optional argument: the Revit version to pick, like 2025.
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
args = ""
If WScript.Arguments.Count > 0 Then
  v = WScript.Arguments(0)
  If Len(v) = 4 And IsNumeric(v) Then args = " -Version " & v
End If
cmd = "powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & here & "\StartupDoctor.ps1""" & args
CreateObject("WScript.Shell").Run cmd, 0, False
