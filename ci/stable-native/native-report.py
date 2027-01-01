"""First stable native observation gate. No production authorization.
Checks explicit native markers produced only after actual assertions and guest
machine observations; missing/pending gates yield no complete report.json.
"""
import hashlib,json
from pathlib import Path
import sys
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(p):return json.loads(Path(p).read_bytes())
def finish(out,profile,identity,source,artifact,lock):
    out=Path(out)
    b=load(out/'baseline.json');a=load(out/'native-app-checks.json');s=load(out/'synthetic-signed/signed-sublab.json')
    if b['source']!=source or b['identity']!=identity or b['artifactSha256']!=artifact or b['lockSha256']!=lock or b['profile']!=profile:
        raise ValueError('baseline identity')
    obs=b['observations'];st=s['gates']
    if not s.get('observations'):raise ValueError('native observations missing')
    def file(rel):
        p=out/rel
        if not p.is_file() or p.is_symlink():raise ValueError('evidence absent '+rel)
        return {'file':rel,'sha256':sha(p)}
    def baseline(key,marker):
        x=obs.get(key,{})
        p=out/(key+'.txt')
        return p.is_file() and not p.is_symlink() and x.get('sha256')==sha(p) and marker in x.get('markers',[]) and marker in p.read_text()
    def actual(*keys):return all(st.get(k)=='actual' for k in keys)
    def app(*keys):return all(a.get(k,{}).get('status')=='actual' for k in keys)
    base_file=file('baseline.json');app_file=file('native-app-checks.json');signed_file=file('synthetic-signed/signed-sublab.json')
    stamp={
      'live_bios':baseline('bios-live','NATIVE_LIVE_BIOS_NO_PROPRIETARY_PASS'),
      'live_uefi':baseline('uefi-live','NATIVE_LIVE_UEFI_NO_PROPRIETARY_PASS') and baseline('uefi-plain-live','NATIVE_LIVE_UEFI_NO_PROPRIETARY_PASS'),
      'bios_installer_refusal_no_disk_mutation':baseline('bios-refusal','NATIVE_BIOS_ACTUAL_INSTALLED_PREFLIGHT_REFUSAL_WITHOUT_PARTITION') and baseline('bios-refusal','NATIVE_BIOS_MAIN_SECONDARY_UNCHANGED_PASS'),
      'installed_uefi_plain_btrfs':baseline('uefi-plain-installed','NATIVE_UEFI_PLAIN_BTRFS_GRUB_PASS'),
      'installed_uefi_luks2_btrfs':baseline('uefi-installed','NATIVE_UEFI_LUKS2_BTRFS_GRUB_PASS'),
      'first_offline_boot':all(baseline(fw+'-installed','NATIVE_OFFLINE_REAL_DESKTOP_AND_ORIGINAL_CHANNEL_TIMER_PASS') for fw in ('uefi-plain','uefi')),
      'official_channel_active_default':all(baseline(fw+'-installed','NATIVE_ACTUAL_MANAGED_CATALOGUE_AND_STABLE_TRUST_PASS') for fw in ('uefi-plain','uefi')),
      'readonly_installer_secure_writable':all(baseline(fw+'-installed','NATIVE_READONLY_STORE_INSTALL_WRITABLE_SECURE_CONFIG_PASS') for fw in ('uefi-plain','uefi')),
      'secondary_disk_unchanged':all('sha256' in obs.get(fw+'-secondary-final',{}) for fw in ('uefi-plain','uefi')) and baseline('bios-refusal','NATIVE_BIOS_MAIN_SECONDARY_UNCHANGED_PASS') and actual('actual_final_secondary_disk_unchanged'),
      'boot_real':actual('missed_expired_edges_forward_voluntary_boot'),
      'desktop_real_session':app('panel_shortcuts','thunderbird_native'),
      'network_real':actual('actual_installed_network_print_and_smb'),
      'printing_discovery':actual('actual_installed_network_print_and_smb','actual_installed_inbound_closed_link_scoped_firewall') and app('hp_native'),
      'scan_smb_office_bazaar':app('scan_native','office_pdf','thunderbird_native') and actual('actual_installed_network_print_and_smb','native_bazaar_gui_install_remove'),
      'package_launcher_smoke':app('offline_flatpaks','hp_native','scan_native','office_pdf','thunderbird_native') and actual('native_bazaar_gui_install_remove'),
      'brand_wallpaper_pair':app('original_wallpaper_and_theme') and actual('native_desktop_wallpaper_preserved_after_boot'),
      'brand_panel_shortcuts':app('panel_shortcuts') and actual('native_desktop_wallpaper_preserved_after_boot'),
      'brand_animations_theme':app('original_wallpaper_and_theme') and (profile=='xfce' or app('animation_theme_runtime')),
      'brand_avatar_gallery':app('avatar_initial','avatar_native_selection') and actual('native_avatar_preserved_after_boot'),
      'brand_native_apps':app('offline_flatpaks','hp_native','scan_native','office_pdf','thunderbird_native') and actual('native_bazaar_gui_install_remove'),
      'preserve_custom_user':app('custom_wallpaper','custom_desktop_preferences') and actual('native_avatar_preserved_after_boot','native_desktop_wallpaper_preserved_after_boot','real_old_boot_mixed_source_and_packages_restored_anti_replay'),
      'preserve_hardware':actual('actual_stateVersion_preserved','real_old_boot_mixed_source_and_packages_restored_anti_replay'),
      'actual_update_button_consent_cancel':actual('actual_manual_check_menu','real_gui_cancel_no_mutation','real_polkit_cancel_no_mutation','real_gui_accept_no_forced_reboot_protected_gc'),
      'signed_metadata_signature':actual('signature_expiry_tamper_notification_dedup','real_gui_accept_no_forced_reboot_protected_gc'),
      'tamper_replay_expiry':actual('signature_expiry_tamper_notification_dedup','actual_signed_index_replay_refused','real_old_boot_mixed_source_and_packages_restored_anti_replay'),
      'generation_prepare_no_forced_reboot':actual('real_gui_accept_no_forced_reboot_protected_gc'),
      'generation_boot_identity':actual('missed_expired_edges_forward_voluntary_boot','actual_pin_only_official_next_generation'),
      'rollback_and_gc':actual('real_gui_accept_no_forced_reboot_protected_gc','real_old_boot_mixed_source_and_packages_restored_anti_replay'),
      'interrupted_transaction_recovery':actual('actual_interrupted_commit_native_recovery'),
      'maintenance_lock':actual('actual_maintenance_lock_refuses_check'),
      'power_network_guards':actual('actual_unavailable_power_detector_no_mutation','actual_virtual_battery_discharging','actual_transport_refused_untrusted_tls_truncated_no_mutation'),
      'notification_availability_dedup':actual('actual_notification_action_consent','signature_expiry_tamper_notification_dedup','actual_manual_check_menu'),
      'no_partial_update':actual('actual_exact_managed_source_state_transitions','actual_interrupted_commit_native_recovery','real_old_boot_mixed_source_and_packages_restored_anti_replay','actual_transport_refused_untrusted_tls_truncated_no_mutation'),
      'state_version_preserved':actual('actual_stateVersion_preserved'),
      'closure_old_new_package_identity':actual('actual_pin_only_official_next_generation','missed_expired_edges_forward_voluntary_boot','real_old_boot_mixed_source_and_packages_restored_anti_replay'),
      'rc4_migration_or_explicit_no_supported_migration':actual('explicit_no_rc4_automatic_migration')
    }
    stamp['live_no_proprietary']=stamp['live_bios'] and stamp['live_uefi']
    # Preserve exact status of each required first-stable gate. Do not write
    # a release-compatible report until EVERY gate has actual observations.
    result={'status':'NATIVE_FIRST_STABLE_OBSERVATIONS_NOT_RELEASE','profile':profile,'source':source,'artifactSha256':artifact,
        'gates':{k:('actual-pass' if v else 'pending-or-failed') for k,v in stamp.items()}}
    result['pending']=[k for k,v in stamp.items() if not v]
    (out/'native-full-status.json').write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
    if result['pending']:
        print('NATIVE_FULL_GATE_INCOMPLETE',result['pending']);raise SystemExit(3)
    # Exact evidence schema consumed by reviewed control. Include explicit
    # readonly installer proof; release control first-stable must use actual
    # BIOS refusal and UEFI plaintext Btrfs, and require this gate.
    evidence={}
    for gate,passed in stamp.items():
        assert passed
        obj=dict(identity=identity,profile=profile,gate=gate,status='pass',artifactSha256=artifact,lockSha256=lock,
            payloadCandidateSha256=None,native=True,checks=[base_file,app_file,signed_file,file('native-full-status.json')])
        p=out/(gate+'.json');p.write_text(json.dumps(obj,sort_keys=True,separators=(',',':'))+'\n')
        evidence[gate]=dict(status='pass',observedSha256=sha(p),native=True)
    (out/'report.json').write_text(json.dumps(dict(schema=1,identity=identity,source=source,lockSha256=lock,profile=profile,lane='first-stable',artifactSha256=artifact,payloadCandidateSha256=None,evidence=evidence),sort_keys=True,indent=2)+'\n')
    print('NATIVE_FIRST_STABLE_FULL_OBSERVED_PASS_NOT_RELEASE',profile,artifact)
