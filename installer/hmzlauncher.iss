; HMZLauncher Custom Inno Setup 7 Script (NT v5.2-alpha Build C137)
; Derlemek icin: "D:\Inno Setup 7\ISCC.exe" installer\hmzlauncher.iss

#define MyAppName "HMZLauncher"
#define MyAppVersion "NT-5.2-alpha-C137"
#define MyAppDisplayVersion "NT v5.2-alpha (Build C137)"
#define MyAppNumericVersion "5.2.137.0"
#define MyAppPublisher "HMZSTUDIOS"
#define MyAppURL "https://hmzstudios98.github.io/HMZLauncher/"
#define MyAppExeName "HMZLauncher.exe"
#define MyAppId "{8F6A9D2B-4E12-4A91-9A55-7B3C9E1D4A02}"
#define SetupAssets "..\hmzlauncher\assets"

[Setup]
AppId={{8F6A9D2B-4E12-4A91-9A55-7B3C9E1D4A02}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppDisplayVersion}
VersionInfoVersion={#MyAppNumericVersion}
VersionInfoProductVersion={#MyAppNumericVersion}
VersionInfoDescription={#MyAppName} Kurulum ve Bakım Sihirbazı
AppPublisher={#MyAppPublisher}
AppPublisherURL=https://hmzstudios98.github.io
AppSupportURL=https://github.com/HMZSTUDIOS98/HMZLauncher/issues
AppUpdatesURL=https://github.com/HMZSTUDIOS98/HMZLauncher/releases
DefaultDirName={autopf}\{#MyAppName}
UsePreviousAppDir=yes
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=..\dist\installer
OutputBaseFilename=HMZLauncher-Setup-{#MyAppVersion}
; Native Inno Setup 7 Dark + Panorama Backdrop + Transparent PNG Logo
SetupIconFile={#SetupAssets}\logo.ico
WizardImageFile=wizard_side.bmp
WizardSmallImageFile={#SetupAssets}\logo.png
WizardBackImageFile={#SetupAssets}\legacy_bg.png
WizardBackColor=#161b22
WizardBackImageOpacity=215
WizardImageStretch=yes
WizardStyle=modern dark hidebevels includetitlebar
DisableWelcomePage=no
DisableProgramGroupPage=yes
DisableReadyPage=yes
UseSetupLdr=yes
Compression=lzma2/ultra64
SolidCompression=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
CloseApplications=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
turkish.SetupWindowTitle=HMZLauncher NT v5.2 — Kurulum Sihirbazı
turkish.WelcomeLabel1=HMZLauncher NT v5.2 Kurulum Sihirbazına Hoş Geldiniz
turkish.WelcomeLabel2=Bu sihirbaz bilgisayarınıza HMZLauncher (NT v5.2-alpha • Build C137) uygulamasını kurar veya mevcut kurulumu günceller.%n%nVanilla, Snapshot, Old Beta, Old Alpha, OptiFine ve modlu (Fabric, Forge, NeoForge, Quilt) Minecraft sürümleri; Ely.by OAuth2 (PKCE), Microsoft ve Bedava (şifresiz) giriş desteği tek pakette hazırdır.
turkish.ClickNext=Devam etmek için İleri'ye, sihirbazdan çıkmak için İptal'e tıklayın.
turkish.FinishedHeadingLabel=HMZLauncher NT v5.2 Kurulumu Başarıyla Tamamlandı!
turkish.FinishedLabelNoIcons=HMZLauncher NT v5.2 sisteminize hazır hale getirildi.
turkish.FinishedLabel=HMZLauncher NT v5.2 sisteminize kuruldu. Masaüstü veya Başlat Menüsü kısayolundan hemen başlatabilirsiniz.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startmenuicon"; Description: "Başlat Menüsü kısayolu oluştur"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\HMZLauncher\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
Name: "{app}\minecraft"; Permissions: users-modify
Name: "{app}\data"; Permissions: users-modify

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: startmenuicon
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"; Tasks: startmenuicon
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{#MyAppName}'ı şimdi başlat"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#MyAppExeName}"; Flags: nowait postinstall skipifnotsilent

[Code]
var
  GameDirPage: TInputOptionWizardPage;
  StudioLinkLbl: TNewStaticText;

procedure StudioLinkClick(Sender: TObject);
var
  ErrCode: Integer;
begin
  ShellExec('open', 'https://hmzstudios98.github.io', '', '', SW_SHOWNORMAL, ewNoWait, ErrCode);
end;

procedure InitializeWizard;
begin
  GameDirPage := CreateInputOptionPage(
    wpSelectDir,
    'Minecraft Oyun Dosyaları Konumu',
    'Sürümler, modlar ve dünyalar nereye kaydedilsin?',
    'HMZLauncher varsayılan olarak Minecraft dosyalarını kendi kurulum klasörünün içine kaydeder. İsterseniz standart .minecraft klasörünü de seçebilirsiniz:',
    True,
    False
  );
  GameDirPage.Add('Launcher klasörünün içi (<kurulum>\minecraft) — Önerilen');
  GameDirPage.Add('Standart Minecraft klasörü (%APPDATA%\.minecraft)');
  GameDirPage.SelectedValueIndex := 0;

  StudioLinkLbl := TNewStaticText.Create(WizardForm);
  StudioLinkLbl.Parent := WizardForm;
  StudioLinkLbl.Caption := 'HMZSTUDIOS • NT v5.2-alpha (Build C137)';
  StudioLinkLbl.Font.Style := [fsUnderline];
  StudioLinkLbl.Font.Color := $fc84c0;
  StudioLinkLbl.Cursor := crHand;
  StudioLinkLbl.OnClick := @StudioLinkClick;
  StudioLinkLbl.Left := ScaleX(16);
  StudioLinkLbl.Top := WizardForm.CancelButton.Top + ScaleY(5);
end;

function JsonEscape(const S: String): String;
begin
  Result := S;
  StringChangeEx(Result, '\', '\\', True);
  StringChangeEx(Result, '"', '\"', True);
end;

function GetChosenGameDir: String;
begin
  if GameDirPage.SelectedValueIndex = 1 then
    Result := ExpandConstant('{userappdata}\.minecraft')
  else
    Result := ExpandConstant('{app}\minecraft');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  GameDir, DataDir, ProfilesPath, ConfigPath, ConfigJson: String;
  ConfigLines: TArrayOfString;
begin
  if CurStep = ssPostInstall then
  begin
    GameDir := GetChosenGameDir;
    DataDir := ExpandConstant('{app}\data');
    ForceDirectories(GameDir);
    ForceDirectories(DataDir);

    ProfilesPath := GameDir + '\launcher_profiles.json';
    if not FileExists(ProfilesPath) then
    begin
      SaveStringToFile(ProfilesPath, '{"profiles": {}, "version": 3}' + #13#10, False);
    end;

    ConfigPath := DataDir + '\config.json';
    if not FileExists(ConfigPath) then
    begin
      ConfigJson :=
        '{' + #13#10 +
        '  "game_directory": "' + JsonEscape(GameDir) + '",' + #13#10 +
        '  "config_version": 3,' + #13#10 +
        '  "show_releases": true,' + #13#10 +
        '  "show_snapshots": true,' + #13#10 +
        '  "show_old_beta": true,' + #13#10 +
        '  "show_old_alpha": true,' + #13#10 +
        '  "show_optifine": true,' + #13#10 +
        '  "background_mode": "legacy",' + #13#10 +
        '  "show_notices": true,' + #13#10 +
        '  "auto_check_updates": true' + #13#10 +
        '}' + #13#10;
      SetArrayLength(ConfigLines, 1);
      ConfigLines[0] := ConfigJson;
      SaveStringsToUTF8FileWithoutBOM(ConfigPath, ConfigLines, False);
    end;
  end;
end;
