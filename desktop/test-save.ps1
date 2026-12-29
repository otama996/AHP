# Drive only the Common Item Dialog belonging to our disposable smoke-test process.
param(
    [Parameter(Mandatory)][int]$AppId,
    [Parameter(Mandatory)][string]$Fixture,
    [ValidateSet('Cancel','Save','Duplicate','Open','Weekly','Monthly')][string]$Action
)
$ErrorActionPreference = 'Stop'
trap { [Console]::Error.WriteLine($_.ScriptStackTrace); break }
$base = (Resolve-Path -LiteralPath "$PSScriptRoot\.tools").Path
$dir = (Resolve-Path -LiteralPath $Fixture).Path
if ((Split-Path -Parent $dir) -ne $base -or
    (Split-Path -Leaf $dir) -notmatch ' (installer|project|store|installed)-[a-zA-Z0-9]{6}$') {
    throw 'Unexpected fixture directory'
}
$appRoot = $dir
if ($Matches[1] -eq 'installed') {
    $pkg = Get-AppxPackage -Name AHP.LocalStoreTest -ErrorAction Stop
    if ($pkg.PackageFamilyName -ne 'AHP.LocalStoreTest_8se7m3e1t0e3c') { throw 'Wrong test package' }
    $appRoot = $pkg.InstallLocation
}
if ((Get-Process -Id $AppId).Path -ne (Join-Path $appRoot 'AHP.exe')) {
    throw 'Unexpected test process'
}
# Resolve native controls only inside this process. No global key presses or clipboard.
Add-Type -TypeDefinition @'
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class TestSaveDialog {
  public delegate bool WindowCallback(IntPtr hwnd,IntPtr arg);
  [DllImport("user32.dll")] static extern bool EnumWindows(WindowCallback cb,IntPtr arg);
  [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent,WindowCallback cb,IntPtr arg);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd,out int pid);
  [DllImport("user32.dll")] static extern int GetDlgCtrlID(IntPtr hwnd);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
  [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr hwnd,StringBuilder name,int size);
  [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr hwnd,StringBuilder name,int size);
  [DllImport("user32.dll")] static extern IntPtr GetDlgItem(IntPtr hwnd,int id);
  [DllImport("user32.dll")] static extern bool IsWindow(IntPtr hwnd);
  static string Title(IntPtr h) {
    var name=new StringBuilder(128);
    GetWindowText(h,name,name.Capacity);
    return name.ToString();
  }
  [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr hwnd,int msg,IntPtr arg,string text);
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr hwnd,int msg,IntPtr arg,IntPtr data);
  static string Class(IntPtr h) {
    var name=new StringBuilder(128);
    GetClassName(h,name,name.Capacity);
    return name.ToString();
  }
  public static IntPtr Find(int pid,string type,int id) {
    var result=IntPtr.Zero;
    EnumWindows((w,unused)=>{
      int owner;
      GetWindowThreadProcessId(w,out owner);
      if(owner!=pid || !IsWindowVisible(w) || Class(w)!="#32770") return true;
      var caption=Title(w);
      if(caption=="Location is not available" || caption=="\u4f4d\u7f6e\u4e0d\u53ef\u7528"){
        PostMessage(w,0x10,IntPtr.Zero,IntPtr.Zero);
        return true;
      }
      if(GetDlgItem(w,1001)==IntPtr.Zero && id==2 && GetWindow(w,4)!=IntPtr.Zero
        && caption!="Save As" && caption!="\u53e6\u5b58\u4e3a") return true;
      EnumChildWindows(w,(c,a)=>{
        if(Class(c)==type && GetDlgCtrlID(c)==id && IsWindowVisible(c)) result=c;
        return result==IntPtr.Zero;
      },IntPtr.Zero);
      return result==IntPtr.Zero;
    },IntPtr.Zero);
    return result;
  }
  [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr hwnd,int cmd);
  [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr hwnd,int flag);
  public static bool Confirm(int pid,IntPtr edit) {
    if(!IsWindow(edit))return true;
    IntPtr save = GetAncestor(edit,2);
    EnumWindows((w,a)=>{
      int owner;
      GetWindowThreadProcessId(w,out owner);
      if(owner!=pid || !IsWindowVisible(w) || Class(w)!="#32770" || GetWindow(w,4)!=save) return true;
      // TDM_CLICK_BUTTON for IDYES on the subdialog owned by this test's Save As dialog.
      var caption=Title(w);
      if(caption=="Location is not available" || caption=="\u4f4d\u7f6e\u4e0d\u53ef\u7528"){
        PostMessage(w,0x10,IntPtr.Zero,IntPtr.Zero);
        return true;
      }
      if(caption!="Confirm Save As" && caption!="\u786e\u8ba4\u53e6\u5b58\u4e3a")return true;
      PostMessage(w,0x466,new IntPtr(6),IntPtr.Zero);
      return false;
    },IntPtr.Zero);
    return !IsWindow(edit);
  }
  public static void Inspect(int pid) {
    EnumWindows((w,a)=>{
      int owner;
      GetWindowThreadProcessId(w,out owner);
      if(owner!=pid || !IsWindowVisible(w)) return true;
      Console.Error.WriteLine("Window {0} {1} parent {2} {3}",Class(w),w,GetWindow(w,4),Title(w));
      EnumChildWindows(w,(c,p)=>{
        if(IsWindowVisible(c) && (Class(c)=="Button" || Class(c)=="Edit" || Class(c)=="DirectUIHWND"))
          Console.Error.WriteLine("Control {0} {1}",Class(c),GetDlgCtrlID(c));
        return true;
      },IntPtr.Zero);
      return true;
    },IntPtr.Zero);
  }
  public static bool SetFile(IntPtr edit,string file) {
    return SendMessage(edit,12,IntPtr.Zero,file)!=IntPtr.Zero;
  }
  public static bool Press(IntPtr button) {
    return PostMessage(button,245,IntPtr.Zero,IntPtr.Zero);
  }
}
'@
function Find-AhpTestControl([string]$Type,[int]$Number) {
    $deadline = [DateTime]::UtcNow.AddSeconds(6)
    do {
        Start-Sleep -Milliseconds 120
        $control = [TestSaveDialog]::Find($AppId,$Type,$Number)
        if ($control -ne [IntPtr]::Zero) { return $control }
    } until ([DateTime]::UtcNow -gt $deadline)
    [TestSaveDialog]::Inspect($AppId)
    throw "Missing test control $Type $Number"
}
function Invoke-AhpTestButton([int]$Number) {
    $button = Find-AhpTestControl 'Button' $Number
    if (-not [TestSaveDialog]::Press($button)) { throw 'Button unavailable' }
}
if ($Action -eq 'Cancel') {
    Invoke-AhpTestButton 2
    return
}
$name = switch ($Action) {
    'Open' { 'conversations-test.json' }
    'Weekly' { 'Weekly.md' }
    'Monthly' { 'Monthly.md' }
    default { 'fixture-identity.json' }
}
$file = Join-Path $dir $name
if ((Test-Path -LiteralPath $file) -ne ($Action -in @('Duplicate','Open'))) { throw 'Unexpected fixture state' }
$editId = if ($Action -eq 'Open') { 1148 } else { 1001 }
$edit = Find-AhpTestControl 'Edit' $editId
Start-Sleep -Milliseconds 500
if (-not [TestSaveDialog]::SetFile($edit,$file)) { throw 'Failed to enter test file name' }
Invoke-AhpTestButton 1
if ($Action -eq 'Duplicate') {
    $deadline = [DateTime]::UtcNow.AddSeconds(6)
    do {
        Start-Sleep -Milliseconds 350
        if ([TestSaveDialog]::Confirm($AppId,$edit)) { return }
    } until ([DateTime]::UtcNow -gt $deadline)
    [TestSaveDialog]::Inspect($AppId)
    throw 'Missing test replacement confirmation'
}
