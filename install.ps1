param([switch]$Offline,[switch]$Uninstall,[switch]$Repair,[switch]$Check)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8='1'
$home92=Join-Path $HOME '.local\share\92k'
$python=Join-Path $home92 'python\python.exe'
function Get-LockedFile($suffix,$out) {
 $row=@(Get-Content installer/bootstrap.lock | Where-Object {$_.EndsWith($suffix)})
 if($row.Count -ne 1){throw 'Unsupported or missing lock'}
 $hash,$url=$row[0].Split(' ')
 Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $out
 if((Get-FileHash -LiteralPath $out -Algorithm SHA256).Hash -ne $hash){throw '文件校验失败，请更新安装包'}
}
$tmp=Join-Path ([IO.Path]::GetTempPath()) ('92k-'+[guid]::NewGuid().ToString('N'))
[void](New-Item $tmp -ItemType Directory)
try {
 $pyok=Test-Path $python
 if(!$pyok){
  $p=Get-Command python.exe -ErrorAction SilentlyContinue
  if($p -and $p.Source -notlike '*WindowsApps*'){
   & $p.Source -c 'import sys;sys.exit(sys.version_info<(3,10))'
   if($LASTEXITCODE -eq 0){$python=$p.Source;$pyok=$true}
  }
 }
 $cli=Join-Path $env:LOCALAPPDATA '92k\bin\92k.exe'
 $missing=@()
 if(!$pyok){$missing+='Python 3.12 (Astral GitHub)'}
 foreach($tool in 'ffmpeg','ffprobe'){if(!(Get-Command "$tool.exe" -ErrorAction SilentlyContinue) -and !(Test-Path "$home92/bin/$tool.exe")){$missing+="$tool (npm)"}}
 $flags=@()
 if($Offline){$flags+='--offline'}
 if($Uninstall){$flags+='--uninstall'}
 if($Repair){$flags+='--repair'}
 if($Check){$flags+='--check'}
 if(!$Offline -and !$Uninstall -and !$Check){
  if(!(Test-Path $cli) -and !(Get-Command 92k.exe -ErrorAction SilentlyContinue)){
    try {
     Get-LockedFile '/install.ps1' "$tmp/cli.ps1"
     & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$tmp/cli.ps1"
     if($LASTEXITCODE -ne 0){throw 'CLI 安装未完成'}
    } catch {Write-Warning '92K CLI 安装未完成，请核对官方安装说明后重试。'}
  }
  if($missing.Count -and (Read-Host "缺少 $($missing -join ', ')。同意下载至 $home92 供本机使用？[y/N]") -match '^(y|yes|是)$'){
    $flags+='--tools'
    if(!$pyok){
      $arch=if([Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString() -eq 'Arm64'){'aarch64'}else{'x86_64'}
      Get-LockedFile "$arch-pc-windows-msvc-install_only_stripped.tar.gz" "$tmp/py.tgz"
      tar.exe -xf "$tmp/py.tgz" -C $tmp
      if($LASTEXITCODE -ne 0 -or (Test-Path "$home92/python")){throw '请检查 Python 目录'}
      [IO.Directory]::CreateDirectory($home92)|Out-Null
      Move-Item -LiteralPath "$tmp/python" -Destination "$home92/python"
      $pyok=$true
    }
  }
 }
 if(!$pyok){
   if($Uninstall -or $Check){throw '需 Python 3.10+ 或按说明手动管理'}
   $dst=Join-Path $HOME '.agents/skills/92k-store-drama'
   if(!(Test-Path $dst)){[void][IO.Directory]::CreateDirectory((Split-Path $dst));Copy-Item -LiteralPath skill -Destination $dst -Recurse}
   Write-Host '仅可策划写稿。缺少 Python，未执行认证体检。已存在的目录保持原样。'
   exit 0
 }
 & $python installer/setup.py @flags
 exit $LASTEXITCODE
} finally {
 if((Resolve-Path -LiteralPath $tmp).Path -eq [IO.Path]::GetFullPath($tmp) -and (Split-Path $tmp -Leaf) -match '^92k-[0-9a-f]{32}$'){
   Remove-Item -LiteralPath $tmp -Force -Recurse
 }
}
