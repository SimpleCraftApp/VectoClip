Option Explicit
Dim shell, files, root, executable
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
root = files.GetParentFolderName(WScript.ScriptFullName)
executable = root & "\desktop\src-tauri\target\debug\vectoclip.exe"
If files.FileExists(root & "\desktop\src-tauri\target\release\vectoclip.exe") Then
  executable = root & "\desktop\src-tauri\target\release\vectoclip.exe"
End If
If Not files.FileExists(executable) Then
  MsgBox "Build the desktop app once using the instructions in README.md.", 48, "VectoClip"
Else
  shell.CurrentDirectory = root
  shell.Run """" & executable & """", 1, False
End If
