$ProgressPreference = 'SilentlyContinue'
$proj = (Resolve-Path '.').Path
$dest = Join-Path $env:LOCALAPPDATA 'Programs\TempoTamer'
if (-not (Test-Path (Join-Path $proj '_desktop\TempoTamer-win32-x64\TempoTamer.exe'))) {
  '没找到 _desktop\TempoTamer-win32-x64。请先从 GitHub Release 下载 TempoTamer-desktop-win-x64.zip，解压到项目文件夹里（解压后是 _desktop 文件夹），再双击这个安装脚本。'
  exit 1
}
"project: $proj"
"install to: $dest"
robocopy (Join-Path $proj '_desktop\TempoTamer-win32-x64') $dest /E /COPY:D /DCOPY:D /NFL /NDL /NJH /NP | Select-Object -Last 3
Copy-Item (Join-Path $proj 'suno2daw\data\icon.ico') (Join-Path $dest 'icon.ico') -Force
[IO.File]::WriteAllText((Join-Path $dest 'project_path.txt'), $proj, (New-Object Text.UTF8Encoding $false))
$sh = New-Object -ComObject WScript.Shell
foreach ($d in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
  try {
    $l = $sh.CreateShortcut((Join-Path $d 'TempoTamer.lnk'))
    $l.TargetPath = (Join-Path $dest 'TempoTamer.exe'); $l.WorkingDirectory = $dest
    $l.IconLocation = (Join-Path $dest 'icon.ico') + ',0'; $l.Description = 'TempoTamer'; $l.Save()
    "shortcut OK: $d"
  } catch { "shortcut FAILED: $d  $_" }
}
icacls (Join-Path $dest 'TempoTamer.exe') | Select-String 'Mandatory'
'--- starting TempoTamer'
$p = Start-Process (Join-Path $dest 'TempoTamer.exe') -PassThru
Start-Sleep 10
if ($p.HasExited) { 'exited with ' + $p.ExitCode } else { 'RUNNING - window should be open' }
