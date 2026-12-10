// Expo's own Metro setup, plus ../shared: code the desktop app uses too (brand icons, the story's words).
const { getDefaultConfig } = require('expo/metro-config')
const path = require('path')

const config = getDefaultConfig(__dirname)
config.watchFolders = [...(config.watchFolders ?? []), path.resolve(__dirname, '../shared')]
module.exports = config
