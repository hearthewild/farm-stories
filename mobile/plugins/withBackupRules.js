// Android's own backup (to the phone owner's Google account) keeps only the automatic farm backup: the sealed file
// in files/Backups/ (src/simple/backup.ts). Nothing else of the app goes to Google: not the settings (the computer's
// pairing code is there), not the farm file as it is, not photos. The file is sealed with the farmer's passphrase, so
// Google gets something only the farmer can open. Android 12+ reads data_extraction_rules.xml; older ones
// backup_rules.xml. The farmer turns automatic backups off in Settings, which deletes the file.
const { withAndroidManifest, withDangerousMod } = require('expo/config-plugins')
const fs = require('fs')
const path = require('path')

const RULES = `<?xml version="1.0" encoding="utf-8"?>
<data-extraction-rules>
  <cloud-backup>
    <include domain="file" path="Backups/" />
  </cloud-backup>
  <device-transfer>
    <include domain="file" path="Backups/" />
  </device-transfer>
</data-extraction-rules>
`
const OLD = `<?xml version="1.0" encoding="utf-8"?>
<full-backup-content>
  <include domain="file" path="Backups/" />
</full-backup-content>
`

module.exports = function withBackupRules(config) {
  config = withAndroidManifest(config, (c) => {
    const app = c.modResults.manifest.application[0]
    app.$['android:allowBackup'] = 'true'
    app.$['android:fullBackupContent'] = '@xml/backup_rules'
    app.$['android:dataExtractionRules'] = '@xml/data_extraction_rules'
    return c
  })
  return withDangerousMod(config, ['android', (c) => {
    const dir = path.join(c.modRequest.platformProjectRoot, 'app', 'src', 'main', 'res', 'xml')
    fs.mkdirSync(dir, { recursive: true })
    fs.writeFileSync(path.join(dir, 'data_extraction_rules.xml'), RULES)
    fs.writeFileSync(path.join(dir, 'backup_rules.xml'), OLD)
    return c
  }])
}
