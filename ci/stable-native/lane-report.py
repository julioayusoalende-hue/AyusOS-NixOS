"""Non-release scoped actual native report; safe after any later failure."""
import hashlib,json
from pathlib import Path
APP={
 'signed-core':{'core_avatar_custom','custom_wallpaper','custom_desktop_preferences'},
 'lan':{'custom_wallpaper','custom_desktop_preferences'},
 'gui':{'offline_flatpaks','avatar_initial','avatar_native_selection','panel_shortcuts','original_wallpaper_and_theme','hp_native','office_pdf','scan_native','thunderbird_native','custom_wallpaper','custom_desktop_preferences'}
}
SUB={
 'signed-core':{'actual_installed_network_print','actual_installed_inbound_closed_link_scoped_firewall','native_existing_printer_queue_preserved_after_boot','native_avatar_preserved_after_boot','native_desktop_wallpaper_preserved_after_boot','explicit_no_rc4_automatic_migration','actual_maintenance_lock_refuses_check','actual_signed_index_replay_refused','actual_transport_refused_untrusted_tls_truncated_no_mutation','actual_unavailable_power_detector_no_mutation','actual_virtual_battery_discharging','actual_notification_action_consent','actual_manual_check_menu','signature_expiry_tamper_notification_dedup','real_gui_cancel_no_mutation','real_polkit_cancel_no_mutation','real_gui_accept_no_forced_reboot_protected_gc','actual_interrupted_commit_native_recovery','actual_pin_only_official_next_generation','missed_expired_edges_forward_voluntary_boot','real_old_boot_mixed_source_and_packages_restored_anti_replay','actual_exact_managed_source_state_transitions','actual_stateVersion_preserved','actual_final_secondary_disk_unchanged'},
 'gui':{'native_avatar_preserved_after_boot','native_desktop_wallpaper_preserved_after_boot','actual_installed_authenticated_smb','native_bazaar_gui_install_remove','actual_final_secondary_disk_unchanged'},
 'lan':{'actual_installed_network_print','actual_installed_authenticated_smb','actual_installed_inbound_closed_link_scoped_firewall','actual_guest_lan_fixture_cleanup','native_existing_printer_queue_preserved_after_boot','actual_existing_printer_queue_preserved_after_signed_boot','native_desktop_wallpaper_preserved_after_boot','actual_final_secondary_disk_unchanged'}
}
# Backend-only is a distinct typed subset; GUI and LAN remain mandatory
# and explicitly pending. Never emit signedLocalhostComplete from it.
APP['signed-backend']=set(APP['signed-core'])
GUI_REQUIRED={'actual_notification_action_consent','actual_manual_check_menu','signature_expiry_tamper_notification_dedup','real_gui_cancel_no_mutation','real_polkit_cancel_no_mutation','real_gui_accept_no_forced_reboot_protected_gc'}
SUB['signed-backend']=SUB['signed-core']|{'actual_signature_expiry_tamper_no_mutation','actual_backend_apply_no_forced_reboot_protected_gc','actual_backend_confirm_booted'}
APP['gui-consent']=set(APP['signed-core'])
# All other signed-core proof remains independently mandatory.
CONSENT_REQUIRED=(GUI_REQUIRED-{'signature_expiry_tamper_notification_dedup'})|{'actual_gui_notification_dedup','actual_gui_confirm_booted','actual_gui_first_exact_source_transition','native_avatar_preserved_after_boot','native_desktop_wallpaper_preserved_after_boot','actual_stateVersion_preserved','actual_final_secondary_disk_unchanged'}
SUB['gui-consent']=SUB['signed-core']|CONSENT_REQUIRED
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(p):
    p=Path(p)
    if not p.is_file() or p.is_symlink():return {}
    return json.loads(p.read_bytes())
def scoped(root):
    root=Path(root);b=load(root/'baseline.json');scope=b.get('scope')
    if scope not in APP:return None
    a=load(root/'native-app-checks.json');s=load(root/'synthetic-signed/signed-sublab.json')
    if s and s.get('scope')!=scope:raise ValueError('mixed lane evidence')
    observed=b.get('observations',{})
    markers=('NATIVE_UEFI_LUKS2_BTRFS_GRUB_PASS','NATIVE_READONLY_STORE_INSTALL_WRITABLE_SECURE_CONFIG_PASS','NATIVE_ACTUAL_MANAGED_CATALOGUE_AND_STABLE_TRUST_PASS','NATIVE_OFFLINE_REAL_DESKTOP_AND_ORIGINAL_CHANNEL_TIMER_PASS')
    def stamp(key,expected):
        file=root/(key+'.txt');r=observed.get(key,{})
        return file.is_file() and not file.is_symlink() and r.get('sha256')==sha(file) and all(m in r.get('markers',[]) and m in file.read_text() for m in expected)
    g={'encrypted_uefi_live':'actual' if stamp('uefi-live',['NATIVE_LIVE_UEFI_NO_PROPRIETARY_PASS']) else 'pending',
       'encrypted_uefi_installed_original_trust':'actual' if stamp('uefi-installed',markers) else 'pending',
       'secondary_disk_after_initial_installed_boot':'actual' if observed.get('uefi-secondary-final',{}).get('sha256') else 'pending'}
    wanted=APP[scope]|({'animation_theme_runtime'} if scope=='gui' and b.get('profile')=='kde' else set())
    for k in sorted(wanted):g['app:'+k]=a.get(k,{}).get('status','pending')
    for k in sorted(SUB[scope]):g['sublab:'+k]=s.get('gates',{}).get(k,'pending')
    pending=[k for k,v in g.items() if v!='actual']
    separate_lan=['sublab:actual_installed_network_print','sublab:actual_installed_inbound_closed_link_scoped_firewall','sublab:native_existing_printer_queue_preserved_after_boot'] if scope in ('signed-core','signed-backend','gui-consent') else ['sublab:actual_installed_authenticated_smb'] if scope=='gui' else []
    if any(g[k]=='actual' for k in separate_lan):raise ValueError('no-TAP scope cannot certify LAN')
    # Show whether the actual signed-localhost subset completed, while the
    # whole core remains incomplete until independently reviewed LAN proof.
    local_complete=(scope=='signed-core' and all(g[k]=='actual' for k in g if k not in separate_lan)
        and b.get('status')=='SCOPED_NATIVE_COMPLETED_NOT_RELEASE' and 'failure' not in b)

    gui_complete=(scope=='gui' and all(g[k]=='actual' for k in g if k not in separate_lan)
        and b.get('status')=='SCOPED_NATIVE_COMPLETED_NOT_RELEASE' and 'failure' not in b)
    separate_gui=['sublab:'+k for k in sorted(GUI_REQUIRED)] if scope=='signed-backend' else []
    if any(g[k]=='actual' for k in separate_gui):raise ValueError('backend-only scope cannot certify GUI')
    backend_complete=(scope=='signed-backend' and all(g[k]=='actual' for k in g if k not in separate_lan+separate_gui)
        and b.get('status')=='SCOPED_NATIVE_COMPLETED_NOT_RELEASE' and 'failure' not in b)
    separate_backend=['sublab:'+k for k in sorted(SUB['signed-core']-CONSENT_REQUIRED) if 'sublab:'+k not in separate_lan] if scope=='gui-consent' else []
    if any(g[k]=='actual' for k in separate_backend):raise ValueError('GUI consent scope cannot certify backend')
    consent_complete=(scope=='gui-consent' and all(g[k]=='actual' for k in g if k not in separate_lan+separate_backend)
        and b.get('status')=='SCOPED_NATIVE_COMPLETED_NOT_RELEASE' and 'failure' not in b)
    complete=not pending and b.get('status')=='SCOPED_NATIVE_COMPLETED_NOT_RELEASE' and 'failure' not in b
    refs={p:sha(root/p) for p in ('baseline.json','native-app-checks.json','synthetic-signed/signed-sublab.json','uefi-live.txt','uefi-installed.txt') if (root/p).is_file() and not (root/p).is_symlink()}
    return dict(status='SCOPED_NATIVE_ACTUAL_COMPLETE_NOT_RELEASE' if complete else 'SCOPED_NATIVE_PARTIAL_NOT_RELEASE',
        scope=scope,profile=b.get('profile'),source=b.get('source'),identity=b.get('identity'),artifactSha256=b.get('artifactSha256'),lockSha256=b.get('lockSha256'),initialSourceState=b.get('initialSourceState'),gates=g,pending=pending,completed=complete,signedLocalhostComplete=local_complete,guiWithoutSmbComplete=gui_complete,backendCoreComplete=backend_complete,guiConsentComplete=consent_complete,separateBackendRequired=separate_backend,separateGuiRequired=separate_gui,separateLanRequired=separate_lan,evidence=refs)
