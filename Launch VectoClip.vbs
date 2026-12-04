Option Explicit
Dim shell, files, root, executable, target, release
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
root = files.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = root
target = shell.Environment("PROCESS")("CARGO_TARGET_DIR")
If Len(target) = 0 Then target = root & "\desktop\src-tauri\target"
executable = target & "\debug\vectoclip.exe"
release = target & "\release\vectoclip.exe"
If files.FileExists(release) Then
  If files.FileExists(executable) Then
    If files.GetFile(release).DateLastModified > files.GetFile(executable).DateLastModified Then executable = release
  Else
    executable = release
  End If
End If
If Not files.FileExists(executable) Then
  MsgBox "Build the desktop app once using the instructions in README.md.", 48, "VectoClip"
Else
  shell.Run """" & executable & """", 1, False
End If
