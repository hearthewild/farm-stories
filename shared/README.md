# shared

Code both apps use, written once: the desktop (`app/`) and the phone (`mobile/`) import from here instead of keeping
copies that drift apart.

- `brandIcons.ts`: the brand's icon set as SVG strings.
- `storyWords.ts`: the words for a plant's story (labels, icons, the line after each moment, changes and jobs).

Rules: plain TypeScript, no imports from either app and no React or React Native, so it builds in both. The
farm's logic and sums belong in the engine (`engine/`), not here.
