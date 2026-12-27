; Script generated for Civil Filing Assistant (民事立案文书助手)
; Encoding: UTF-8 with BOM (required by Inno Setup 6 for Chinese string literals)

#ifndef AppVersion
  #define AppVersion "0.0.0-dev"
#endif
#ifndef StagingDir
  #define StagingDir "..\dist\民事立案文书助手"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist\installer"
#endif
#ifndef OutputBaseFilename
  #define OutputBaseFilename "Civil-Filing-Assistant-" + AppVersion + "-Windows-x64-Setup"
#endif
#ifndef IconFile
  #define IconFile "..\assets\app_icon.ico"
#endif
#ifndef LicenseFile
  #define LicenseFile "..\LICENSE"
#endif

[Setup]
AppId={{8F3E1C4A-7C2B-4B9E-9A51-6D0F4E2B8C17}
AppName=民事立案文书助手
AppVerName=民事立案文书助手 {#AppVersion}
AppVersion={#AppVersion}
AppPublisher=Civil Filing Assistant
AppPublisherURL=https://github.com/YGone-001/civil-filing-assistant
AppSupportURL=https://github.com/YGone-001/civil-filing-assistant/issues
DefaultDirName={autopf}\民事立案文书助手
DefaultGroupName=民事立案文书助手
DisableProgramGroupPage=auto
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\民事立案文书助手.exe
UninstallDisplayName=民事立案文书助手 {#AppVersion}
LicenseFile={#LicenseFile}
OutputDir={#OutputDir}
OutputBaseFilename={#OutputBaseFilename}
Compression=lzma2/normal
SolidCompression=no

[Languages]
#ifdef ChineseLanguageFile
Name: "chinesesimplified"; MessagesFile: "{#ChineseLanguageFile}"
#else
Name: "default"; MessagesFile: "compiler:Default.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式(&D)"; GroupDescription: "附加快捷方式:"

[Files]
; Exclude only the root sources directory on this recursive pass. The LGPL notices
; under licenses\Qt-for-Python\sources must still be included.
Source: "{#StagingDir}\*"; DestDir: "{app}"; Excludes: "\sources\*"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#StagingDir}\sources\*"; DestDir: "{app}\sources"; Flags: ignoreversion recursesubdirs createallsubdirs nocompression

[Icons]
Name: "{group}\民事立案文书助手"; Filename: "{app}\民事立案文书助手.exe"
Name: "{group}\第三方许可说明"; Filename: "{app}\THIRD_PARTY_NOTICES.md"
Name: "{group}\卸载民事立案文书助手"; Filename: "{uninstallexe}"
Name: "{autodesktop}\民事立案文书助手"; Filename: "{app}\民事立案文书助手.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\民事立案文书助手.exe"; Description: "立即运行 民事立案文书助手"; Flags: nowait postinstall skipifsilent
