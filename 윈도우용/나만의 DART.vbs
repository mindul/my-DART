' Double-click on Windows: starts the app without a console window.
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
On Error Resume Next
sh.Run "pyw -3 """ & root & "\app\server.py""", 0, False
If Err.Number <> 0 Then
  Err.Clear
  sh.Run "pythonw """ & root & "\app\server.py""", 0, False
  If Err.Number <> 0 Then MsgBox "Python is required. Install it from python.org and try again.", 48, "MY DART"
End If
