#!/bin/bash
# Ephemeral GitHub-hosted Mac only. Never use a development identity for a public tag.
set -euo pipefail
umask 077
[[ ${GITHUB_ACTIONS:-} == true && ${GITHUB_REF:-} == refs/tags/v* ]] || exit 2
: "${MACOS_CERT_P12_BASE64:?请配置 Developer ID Application 证书}"
: "${MACOS_CERT_PASSWORD:?缺少证书密码}"
: "${MACOS_TEAM_ID:?缺少固定的 Apple 团队 ID}"
: "${NOTARY_KEY_BASE64:?缺少 App Store Connect API 密钥}"
: "${NOTARY_KEY_ID:?缺少公证密钥 ID}"
: "${NOTARY_ISSUER_ID:?缺少公证签发者 ID}"
[[ $MACOS_TEAM_ID =~ ^[A-Z0-9]{10}$ ]] || exit 2
: "${RUNNER_TEMP:?}"

work=$(mktemp -d "$RUNNER_TEMP/yuliu-sign.XXXXXXXX")
kc="$work/release.keychain-db"
password=$(openssl rand -hex 24)
login="$HOME/Library/Keychains/login.keychain-db"
cleanup() {
  set +e
  security list-keychains -d user -s "$login"
  security delete-keychain "$kc" || true
  rm -rf -- "${work:?}"
}
trap cleanup EXIT
security create-keychain -p "$password" "$kc"
security unlock-keychain -p "$password" "$kc"
security list-keychains -d user -s "$kc" "$login"
printf %s "$MACOS_CERT_P12_BASE64" | base64 -D > "$work/cert.p12"
security import "$work/cert.p12" -k "$kc" -P "$MACOS_CERT_PASSWORD" -T /usr/bin/codesign
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$password" "$kc" >/dev/null
unset MACOS_CERT_P12_BASE64 MACOS_CERT_PASSWORD
identity=$(security find-identity -v -p codesigning "$kc" | awk -v team="($MACOS_TEAM_ID)" '/"Developer ID Application: / && index($0,team) {print $2}')
[[ "$identity" =~ ^[A-F0-9]{40}$ ]] || { echo "需要唯一的同团队 Developer ID Application 身份。" >&2; exit 1; }
export YULIU_CODESIGN_IDENTITY="$identity" PYINSTALLER_STRICT_BUNDLE_CODESIGN_ERROR=1
printf %s "$NOTARY_KEY_BASE64" | base64 -D > "$work/AuthKey.p8"
unset NOTARY_KEY_BASE64
python -m PyInstaller --noconfirm --clean packaging/yuliu_macos.spec
app=dist/Yuliu.app
req='identifier "io.yuliu.app" and anchor apple generic and certificate 1[field.1.2.840.113635.100.6.2.6] exists and certificate leaf[field.1.2.840.113635.100.6.1.13] exists and certificate leaf[subject.OU] = "'"$MACOS_TEAM_ID"'"'
codesign --verify --deep --strict -R="$req" "$app"
ditto -c -k --sequesterRsrc --keepParent "$app" "$work/submission.zip"
xcrun notarytool submit "$work/submission.zip" --key "$work/AuthKey.p8" \
  --key-id "$NOTARY_KEY_ID" --issuer "$NOTARY_ISSUER_ID" --wait --timeout 15m
xcrun stapler staple "$app"
xcrun stapler validate "$app"
spctl --assess -t execute "$app"
