[Setup]
#ifndef MyAppVersion
  #define MyAppVersion "3.1.0"
#endif

AppName=WG Split VPN
AppVersion={#MyAppVersion}
AppPublisher=DaniilNadeo
AppPublisherURL=https://github.com/DaniilNadeo/wg-split-vpn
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

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[CustomMessages]
english.CreateDesktopIcon=Create a desktop shortcut
russian.CreateDesktopIcon=Создать ярлык на Рабочем столе
english.LaunchApp=Launch WG Split VPN
russian.LaunchApp=Запустить WG Split VPN

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\WG-Split-VPN\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autodesktop}\WG Split VPN"; Filename: "{app}\WG-Split-VPN.exe"; IconFilename: "{app}\WG-Split-VPN.exe"; Tasks: desktopicon
Name: "{group}\WG Split VPN"; Filename: "{app}\WG-Split-VPN.exe"; IconFilename: "{app}\WG-Split-VPN.exe"

[Run]
Filename: "{app}\WG-Split-VPN.exe"; Description: "{cm:LaunchApp}"; Flags: nowait postinstall skipifsilent shellexec

[UninstallRun]
Filename: "schtasks.exe"; Parameters: "/Delete /TN ""WGSplitVPN_Autostart"" /F"; Flags: runhidden; RunOnceId: "DelAutostartTask"
Filename: "schtasks.exe"; Parameters: "/Delete /TN ""WGSplitVPN_Elevated"" /F"; Flags: runhidden; RunOnceId: "DelElevatedTask"