Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = fso.BuildPath(baseDir, ".venv\Scripts\pythonw.exe")
script = fso.BuildPath(baseDir, "pet.py")
launcher = fso.BuildPath(baseDir, "launcher.py")
shell.CurrentDirectory = baseDir
If fso.FileExists(pythonw) Then
    shell.Run """" & pythonw & """ """ & script & """", 0, False
Else
    shell.Run "python """ & launcher & """ --silent", 0, False
End If
