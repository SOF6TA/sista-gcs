; Script Inno Setup pour l'installeur Windows de SISTA GCS.
; Construit automatiquement par le pipeline CI GitHub Actions
; (.github/workflows/build-windows.yml) a partir du bundle PyInstaller
; (dist\sista_gcs\, produit par pyinstaller\sista_gcs.spec).
;
; Compilation locale (si ISCC est installe) :
;   iscc windows\sista_gcs.iss /DMyAppVersion=0.1.0 /DSourceDir=dist\sista_gcs

#ifndef MyAppVersion
#define MyAppVersion "0.1.0"
#endif
#ifndef SourceDir
#define SourceDir "..\dist\sista_gcs"
#endif

#define MyAppName "SISTA GCS"
#define MyAppPublisher "SISTA ROBOTIC.DZ -- CRTI/URFA Alger"
#define MyAppExeName "sista_gcs.exe"
#define MyAppURL "https://sista-robotic.dz"

[Setup]
AppId={{B6C2E6B2-6B8F-4E26-9B0B-6B5D7B3F7E1A}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={autopf}\SISTA GCS
DefaultGroupName=SISTA GCS
DisableProgramGroupPage=yes
OutputDir=..\dist_installer
OutputBaseFilename=SISTA_GCS_Setup_{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\app\resources\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
PrivilegesRequired=lowest
DisableReadyPage=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Creer une icone sur le Bureau"; GroupDescription: "Icones additionnelles :"

[Files]
; Recopie integrale du bundle PyInstaller "onedir" (exe + toutes ses
; dependances : Qt, QtWebEngine, roslibpy/autobahn/twisted, resources de
; l'appli -- carte, leaflet embarque, icone).
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Desinstaller SISTA GCS"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Lancer SISTA GCS"; Flags: nowait postinstall skipifsilent
