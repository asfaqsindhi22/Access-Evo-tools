' Starts Local Care Assistant with no console window.
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
appDir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.Environment("PROCESS")("PLAYWRIGHT_BROWSERS_PATH") = appDir & "\browsers"
sh.CurrentDirectory = appDir
sh.Run """" & appDir & "\python\pythonw.exe"" -m lca", 0, False
