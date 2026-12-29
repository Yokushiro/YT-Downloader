; Inno Setup script for YT Downloader
; Компиляция: ISCC.exe installer.iss  (или кнопка Compile в Inno Setup)

#define MyAppName "YT Downloader"
#ifndef MyAppVersion
  #define MyAppVersion "1.2.3"
#endif
#define MyAppPublisher "Yokushiro"
#define MyAppExe "YT-Downloader.exe"
#define DonateUrl "https://boosty.to/yokushiro/donate"

[Setup]
AppId={{7B5D2C6E-3F1A-4E8B-9C47-5A2D8E1F6B90}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#DonateUrl}
AppSupportURL={#DonateUrl}
; Системный диск по умолчанию: C:\Program Files\YT Downloader (пользователь может выбрать другой путь)
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Страница выбора папки установки показывается всегда
DisableDirPage=no
; Лицензионное соглашение не используется — вместо него страница с донатом (см. [Code])
OutputDir=installer
OutputBaseFilename=YT-Downloader-Setup-{#MyAppVersion}
UninstallDisplayIcon={app}\{#MyAppExe}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog
SetupIconFile=app.ico

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на &рабочем столе"; GroupDescription: "Дополнительные ярлыки:"

[Files]
Source: "dist\YT-Downloader.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "app.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; Меню «Пуск» (оттуда ярлык можно закрепить на панели задач)
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; IconFilename: "{app}\{#MyAppExe}"
; Рабочий стол
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; IconFilename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Запустить {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
procedure DonateClick(Sender: TObject);
var
  ErrorCode: Integer;
begin
  ShellExec('open', '{#DonateUrl}', '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
end;

procedure InitializeWizard;
var
  Page: TWizardPage;
  Txt: TNewStaticText;
  Btn: TNewButton;
begin
  { Страница вместо лицензионного соглашения: идёт сразу после приветствия }
  Page := CreateCustomPage(wpWelcome, 'Поддержка разработчика',
    'Программа распространяется бесплатно');

  Txt := TNewStaticText.Create(Page);
  Txt.Parent := Page.Surface;
  Txt.AutoSize := False;
  Txt.WordWrap := True;
  Txt.Left := 0;
  Txt.Top := 0;
  Txt.Width := Page.SurfaceWidth;
  Txt.Height := ScaleY(110);
  Txt.Caption :=
    'Спасибо, что устанавливаете {#MyAppName}!' + #13#10 + #13#10 +
    'Лицензионное соглашение не требуется: программу можно использовать свободно. ' +
    'Если она оказалась вам полезной, вы можете поддержать разработчика донатом на Boosty — ' +
    'это поможет развивать приложение дальше.' + #13#10 + #13#10 +
    '{#DonateUrl}';

  Btn := TNewButton.Create(Page);
  Btn.Parent := Page.Surface;
  Btn.Left := 0;
  Btn.Top := Txt.Top + Txt.Height + ScaleY(8);
  Btn.Width := ScaleX(230);
  Btn.Height := ScaleY(28);
  Btn.Caption := 'Поддержать разработчика (Boosty)';
  Btn.OnClick := @DonateClick;
end;
