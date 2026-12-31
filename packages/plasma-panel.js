var decorationDefaults = new ConfigFile("/etc/xdg/breezerc");
decorationDefaults.group = "Common";
var decoration = new ConfigFile("breezerc");
decoration.group = "Common";
for (var key of ["ShadowSize", "ShadowStrength", "ShadowColor", "OutlineEnabled"]) {
    var value = decorationDefaults.readEntry(key, "");
    if (value !== "") {
        decoration.writeEntry(key, value);
    }
}

// AyusOS NixOS RC2 variant of the imported Rolling layout. Plasma executes
// this for an initial layout; no existing user configuration gets rewritten.
var panel = new Panel;
panel.location = "bottom";
panel.alignment = "center";
panel.lengthMode = "fill";
panel.hiding = "none";
panel.opacity = "adaptive";
panel.height = 44;
// Plasma 6.8: «Solo miniaplicaciones» (applets only), not the panel itself.
panel.floating = false;
panel.floatingApplets = true;

var leftSpacer = panel.addWidget("org.kde.plasma.panelspacer");
leftSpacer.currentConfigGroup = ["General"];
leftSpacer.writeConfig("expanding", true);

var kickoff = panel.addWidget("org.kde.plasma.kickoff");
kickoff.currentConfigGroup = ["General"];
kickoff.writeConfig("icon", "ayusos-inicio");
kickoff.writeConfig("switchCategoryOnHover", true);

var tasks = panel.addWidget("org.kde.plasma.icontasks");
var panelDefaults = new ConfigFile("/usr/share/ayusos/plasma-panel.ini");
panelDefaults.group = "Panel";
tasks.currentConfigGroup = ["General"];
tasks.writeConfig("launchers", panelDefaults.readEntry("Launchers"));
// Keep the menu and task icons compact between the expanding spacers.
// Plasma balances two spacers by accounting for the width of the right tray.
tasks.writeConfig("fill", false);
var rightSpacer = panel.addWidget("org.kde.plasma.panelspacer");
rightSpacer.currentConfigGroup = ["General"];
rightSpacer.writeConfig("expanding", true);
panel.addWidget("org.kde.plasma.marginsseparator");
panel.addWidget("org.kde.plasma.systemtray");
var clock = panel.addWidget("org.kde.plasma.digitalclock");
clock.currentConfigGroup = ["Appearance"];
clock.writeConfig("dateDisplayFormat", panelDefaults.readEntry("ClockDateDisplayFormat", "BelowTime"));
panel.addWidget("org.kde.plasma.showdesktop");

for (var desktop of desktopsForActivity(currentActivity())) {
    desktop.wallpaperPlugin = "org.kde.image";
    desktop.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
    desktop.writeConfig("Image", "file:///usr/local/share/wallpapers/Next");
}
