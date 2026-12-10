// The phone's look: the same "living ecosystem" colours as the desktop app (app/src/index.css), light and dark.
import { Platform, useColorScheme } from 'react-native'

export type Palette = {
  paper: string; card: string; ink: string; muted: string; faint: string; brand: string; onBrand: string
  wash: string; line: string; rule: string; warn: string; dark: boolean
}

const LIGHT: Palette = {
  paper: '#fbf7ee', card: '#ffffff', ink: '#14281c', muted: '#4d5d52', faint: '#77867b', brand: '#1f6f4a',
  onBrand: '#fbf7ee', wash: '#d5ebdd', line: 'rgba(20,40,28,0.10)', rule: 'rgba(20,40,28,0.24)', warn: '#9a3e1b', dark: false,
}
const DARK: Palette = {
  paper: '#133020', card: '#17392a', ink: '#eef3e6', muted: 'rgba(238,243,230,0.72)', faint: 'rgba(238,243,230,0.5)',
  brand: '#b5df6a', onBrand: '#10241a', wash: 'rgba(181,223,106,0.16)', line: 'rgba(238,243,230,0.10)',
  rule: 'rgba(238,243,230,0.18)', warn: '#f0a07a', dark: true,
}

export function usePalette(): Palette {
  return useColorScheme() === 'dark' ? DARK : LIGHT
}

// Serif titles like the desktop's; the system serif keeps the app small (no font files to ship). Android has no Georgia:
// its own serif (Noto Serif) is the nearest.
export const TITLE = Platform.OS === 'android' ? 'serif' : 'Georgia'

// Colours of the farm's own map layers, the same on every screen.
export const LAYER_COLOURS: Record<string, string> = {
  land: '#e9d8a6', plot: '#94d2bd', grove: '#52b788', bed: '#b7e4c7', water: '#48cae4', building: '#bcb8b1',
  compost: '#a98467', nursery: '#90be6d', road: '#d6ccc2', wild: '#2d6a4f', irrigation_zone: '#4cc9f0',
  fence: '#bc6c25', path: '#dda15e', irrigation_line: '#4895ef', swale: '#00b4d8', hedge: '#40916c', stream: '#48cae4',
}
