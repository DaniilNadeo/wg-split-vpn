[Setup]
#ifndef MyAppVersion
  #define MyAppVersion "3.0"
#endif

AppName=WG Split VPN
AppVersion={#MyAppVersion}
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={autopf}\WG Split VPN
DefaultGroupName=WG Split VPN
SetupIconFile=app.ico
UninstallDisplayIcon={app}\WG-Split-VPN.exe
OutputDir=installer_out
OutputBaseFilename=WG-Split-VPN-Setup
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=admin

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на Рабочем столе"; GroupDescription: "Дополнительные значки:"

[Files]
Source: "dist\WG-Split-VPN\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autodesktop}\WG Split VPN"; Filename: "{app}\WG-Split-VPN.exe"; IconFilename: "{app}\WG-Split-VPN.exe"; Tasks: desktopicon
Name: "{group}\WG Split VPN"; Filename: "{app}\WG-Split-VPN.exe"; IconFilename: "{app}\WG-Split-VPN.exe"

[Run]
Filename: "{app}\WG-Split-VPN.exe"; Description: "Запустить WG Split VPN"; Flags: nowait postinstall skipifsilent shellexec

[UninstallRun]
Filename: "schtasks.exe"; Parameters: "/Delete /TN ""WGSplitVPN_Autostart"" /F"; Flags: runhidden; RunOnceId: "DelAutostartTask"
Filename: "schtasks.exe"; Parameters: "/Delete /TN ""WGSplitVPN_Elevated"" /F"; Flags: runhidden; RunOnceId: "DelElevatedTask"
