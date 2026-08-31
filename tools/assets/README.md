# tools/assets/

This folder holds `map_bus1.png`, the game's own overview map extracted from
`material/ui/mission/map.dds` for the mission editor's map picker background.

It's `.gitignore`d (copyrighted SCS Software game texture, not ours to redistribute) —
this folder will be empty after a fresh clone. Generate it locally:

```
cd tools
python extract_map_image.py
```
