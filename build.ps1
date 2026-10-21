# ============================================================
#  Dong goi PPC Tool
#    .\build.bat        -> ban day du        : dist\PPC_Tool\PPC_Tool.exe         + dist\PPC_Tool_v<ver>.zip
#    .\build.bat log    -> ban demo Task 7/7.1: dist\PPC_Log_Demo\PPC_Log_Demo.exe + dist\PPC_Log_Demo_v<ver>.zip
#  (File nay chi dung chu khong dau de Windows PowerShell 5.1 doc dung)
# ============================================================
param([string]$Edition = 'full')
$ErrorActionPreference = 'Continue'
Set-Location -Path $PSScriptRoot

$LogOnly = ($Edition -eq 'log')
if ($LogOnly) {
    $AppName = 'PPC_Log_Demo'
    $Entry = 'main_log_demo.py'
} else {
    $AppName = 'PPC_Tool'
    $Entry = 'main_app_v2.py'
}
Write-Host "=== Dong goi ban: $AppName ($Entry) ===" -ForegroundColor Yellow

function Fail([string]$msg) {
    Write-Host ""
    Write-Host "[LOI] $msg" -ForegroundColor Red
    Read-Host "Nhan Enter de dong" | Out-Null
    exit 1
}

if (Get-Process -Name $AppName -ErrorAction SilentlyContinue) {
    Fail "$AppName.exe dang chay - hay dong tool roi chay lai build."
}

Write-Host "[1/5] Kiem tra cu phap cac file code..." -ForegroundColor Cyan
$files = @('main_app_v2.py', 'main_log_demo.py', 'app_edition.py', 'make_icon.py', 'app_config.py', 'ccs_common.py', 'ejbca_common.py', 'task_check_cert.py',
           'task_gia_han_cert.py', 'task_export_cert_vpn.py', 'task_bao_cao_ngay.py', 'task_thong_ke_thu7.py', 'task_kiem_tra_tldu.py', 'task_thong_ke_loi.py',
           'task_xep_lich.py', 'main_roster_demo.py', 'roster_help.py', 'app_help.py', 'help_viewer.py',
           'cau_hinh_cham.py', 'cau_hinh_excel.py', 'lich_su_cham.py', 'cau_hinh_ui.py', 'ui_style.py',
           'task_bao_cao_kpi.py', 'task_hau_kiem_icd.py', 'task_chuyen_viec_59.py', 'task_ra_soat_log_nkxl.py')
python -m py_compile @files
if ($LASTEXITCODE -ne 0) { Fail "Co file .py loi cu phap (xem file va dong o tren)." }

Write-Host "[2/5] Cai thu vien can thiet va PyInstaller..." -ForegroundColor Cyan
python -m pip install -r requirements.txt pyinstaller
if ($LASTEXITCODE -ne 0) { Fail "Cai thu vien that bai (xem loi o tren)." }

Write-Host "[3/5] Dong goi bang PyInstaller (dang thu muc: mo nhanh, it bi antivirus bao nham)..." -ForegroundColor Cyan
# --collect-data customtkinter : file giao dien / theme cua customtkinter
# --collect-data playwright    : driver dieu khien trinh duyet cua Playwright (trinh duyet dung Chrome co san tren may)
# --collect-all selenium       : (ban day du) toan bo selenium + selenium-manager.exe cho task Kiem tra cert / KPI
# --hidden-import keyring...   : backend Windows Credential Manager (keyring nap dong nen PyInstaller khong tu thay)
# --copy-metadata keyring      : keyring can metadata de tim backend
# --add-data template;template : template Excel nam trong goi (find_resource tim duoc ca trong goi lan canh exe)
# --exclude-module ...         : thu vien nang khong dung trong ban exe (easyocr/torch chi la du phong tuy chon cua KPI)
$pyiArgs = @(
    '--noconfirm', '--clean', '--windowed', '--onedir', '--name', $AppName,
    '--collect-data', 'customtkinter',
    '--collect-data', 'playwright',
    '--hidden-import', 'keyring.backends.Windows',
    '--copy-metadata', 'keyring',
    '--exclude-module', 'easyocr', '--exclude-module', 'torch', '--exclude-module', 'torchvision',
    '--exclude-module', 'matplotlib', '--exclude-module', 'scipy', '--exclude-module', 'IPython'
)
if ($LogOnly) {
    # Ban demo: CHI dua code Task 7 / 7.1 vao goi (khong co code EJBCA, Work 59, KPI, Hau kiem... va dia chi noi bo cua chung)
    $otherModules = @('task_check_cert', 'task_gia_han_cert', 'task_export_cert_vpn', 'task_bao_cao_ngay', 'task_thong_ke_thu7', 'task_kiem_tra_tldu', 'pymysql',
                      'task_xep_lich', 'main_roster_demo', 'roster_help',
                      'task_thong_ke_loi', 'task_bao_cao_kpi', 'task_hau_kiem_icd', 'task_chuyen_viec_59',
                      'ejbca_common', 'main_export_Cert_VPN', 'task_clean_junk', 'main_app',
                      'selenium', 'pyautogui', 'pandas')
    foreach ($mod in $otherModules) { $pyiArgs += @('--exclude-module', $mod) }
    $pyiArgs += @('--add-data', 'template\Ra soat Log, NKXL.xlsx;template')
    if (Test-Path 'assets\icon') { $pyiArgs += @('--add-data', 'assets\icon;assets\icon') }
} else {
    # Selenium ban moi nap module con kieu "lazy" -> PyInstaller khong tu thay -> gom TOAN BO (module con + du lieu + selenium-manager)
    $pyiArgs += @('--collect-all', 'selenium', '--add-data', 'template;template')
    if (Test-Path 'assets\icon') { $pyiArgs += @('--add-data', 'assets\icon;assets\icon') }
}
# Bieu tuong: assets\app.ico (ban demo uu tien assets\app_demo.ico). Khong co file -> giu bieu tuong mac dinh
# Co anh PNG (assets\app.png / app_demo.png) -> LUON tao lai .ico tu PNG moi lan build
# (khong so ngay sua file: copy anh co san vao thi Windows giu ngay sua cu -> se dung nham .ico cu)
foreach ($n in @('app', 'app_demo')) {
    $png = "assets\$n.png"; $ico = "assets\$n.ico"
    if (Test-Path $png) {
        python make_icon.py $png $ico
        if ($LASTEXITCODE -ne 0) { Fail "Khong chuyen duoc $png sang .ico (xem loi o tren)." }
    }
}
$icon = $null
if ($LogOnly -and (Test-Path 'assets\app_demo.ico')) { $icon = 'assets\app_demo.ico' }
elseif (Test-Path 'assets\app.ico') { $icon = 'assets\app.ico' }
if ($icon) {
    Write-Host "    Bieu tuong: $icon" -ForegroundColor Cyan
    $pyiArgs += @('--icon', $icon, '--add-data', "$icon;assets")
} else {
    Write-Host "    (Chua co assets\app.ico -> dung bieu tuong mac dinh)" -ForegroundColor DarkYellow
}
$pyiArgs += $Entry
python -m PyInstaller @pyiArgs
if ($LASTEXITCODE -ne 0) {
    Fail "PyInstaller that bai. Neu bao chua ho tro phien ban Python dang dung, hay cai Python 3.12/3.13 roi chay lai."
}

Write-Host "[4/5] Copy template canh file exe (thay template khong can dong goi lai)..." -ForegroundColor Cyan
if ($LogOnly) {
    New-Item -ItemType Directory -Force -Path "dist\$AppName\template" | Out-Null
    Copy-Item -LiteralPath 'template\Ra soat Log, NKXL.xlsx' -Destination "dist\$AppName\template\" -Force
} else {
    Copy-Item -Path 'template' -Destination "dist\$AppName\template" -Recurse -Force
}

Write-Host "[5/5] Nen thanh file zip de gui..." -ForegroundColor Cyan
$m = Select-String -Path 'main_app_v2.py' -Pattern 'APP_VERSION\s*=\s*\W([\d.]+)' | Select-Object -First 1
$ver = if ($m) { $m.Matches[0].Groups[1].Value } else { 'x' }
$zip = "dist\${AppName}_v$ver.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path "dist\$AppName" -DestinationPath $zip -Force
if (-not (Test-Path $zip)) { Fail "Khong tao duoc file zip." }

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host " XONG!" -ForegroundColor Green
Write-Host "  - Chay thu : $PSScriptRoot\dist\$AppName\$AppName.exe"
Write-Host "  - Gui di   : $PSScriptRoot\$zip  (giai nen ra roi chay $AppName.exe)"
Write-Host "  May nguoi dung can cai san Google Chrome."
Write-Host "============================================================" -ForegroundColor Green
Read-Host "Nhan Enter de dong" | Out-Null
