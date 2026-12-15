#!/bin/sh
set -eu
cd "$(dirname "$0")"
base="$HOME/.local/share/92k"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
fetch(){
 row=$(grep -F -- "$1" installer/bootstrap.lock)
 [ "$(printf '%s\n' "$row" | wc -l)" -eq 1 ] || exit 1
 hash=$(printf '%s' "$row"|cut -d' ' -f1)
 curl --proto '=https' --proto-redir '=https' -fsSL "$(printf '%s' "$row"|cut -d' ' -f2)" -o "$2"
 if command -v sha256sum >/dev/null; then got=$(sha256sum "$2"); else got=$(shasum -a 256 "$2"); fi
 [ "$(printf '%s' "$got"|cut -d' ' -f1)" = "$hash" ] || { echo '文件校验失败，请更新安装包'; exit 1; }
}
py="$base/python/bin/python3"
if [ ! -x "$py" ]; then py=python3; fi
missing=''
if ! "$py" -c 'import sys;sys.exit(sys.version_info<(3,10))' 2>/dev/null; then missing='Python (Astral GitHub)'; py=''; fi
for tool in ffmpeg ffprobe; do
 if ! command -v "$tool" >/dev/null && [ ! -x "$base/bin/$tool" ]; then missing="$missing $tool (npm)"; fi
done
case " $* " in
 *' --offline '*|*' --uninstall '*|*' --check '*) ;;
 *)
 if ! command -v 92k >/dev/null && [ ! -x "$HOME/.local/bin/92k" ]; then
   fetch '/install.sh' "$tmp/cli.sh"
   sh "$tmp/cli.sh" || echo '请检查官方 CLI 安装说明'
 fi
 if [ -n "$missing" ]; then
   printf '缺少 %s。是否下载到 %s 供本机使用？[y/N] ' "$missing" "$base"
   read -r ans
   case "$ans" in
    y|Y|yes|是)
     set -- "$@" --tools
     if [ -z "$py" ]; then
      case "$(uname -s)" in Darwin) os=apple-darwin;; Linux) os=unknown-linux-gnu;; *) exit 1;; esac
      case "$(uname -m)" in aarch64|arm64) arch=aarch64;; x86_64) arch=x86_64;; *) exit 1;; esac
      fetch "$arch-$os-install_only_stripped.tar.gz" "$tmp/py.tgz"
      tar -xzf "$tmp/py.tgz" -C "$tmp"
      mkdir -p "$base"
      [ ! -e "$base/python" ] || exit 1
      mv "$tmp/python" "$base/python"
      py="$base/python/bin/python3"
     fi;;
   esac
 fi;;
esac
if [ -z "$py" ]; then
 case " $* " in *' --uninstall '*|*' --check '*) exit 1;; esac
 dst="$HOME/.agents/skills/92k-store-drama"
 mkdir -p "$HOME/.agents/skills"
 if [ ! -e "$dst" ] && [ ! -L "$dst" ]; then cp -R skill "$dst"; fi
 echo '仅可策划写稿。缺少 Python，未执行认证体检。已存在目录保持原样。'
 exit 0
fi
exec "$py" installer/setup.py "$@"
