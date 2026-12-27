# Changelog

## 2026-12-27

Support for re[in]comp 1.12.0 and later. If you installed HD textures with an earlier version of the player, replace the patcher's files with the new ones and run `HD-Textures.cmd` again after updating the player.

- Added: DXT, the format the player uses for its own textures since 1.12.0. It needs less disk space than BC7 and converts about twice as fast, but the quality loss is easier to see. BC7 is still the default.
- Fixed: HD textures installed before the update were no longer used, because the player now has a different cache folder. The patcher moves them there without converting them again.
- Fixed: adding packs failed with an error for every file that contains textures.
- Run the patcher again after changing **Display → Texture compression** in the player, because that also changes the cache folder.

re[in]comp 1.11.0 still works.

## 2026-12-26

First release.
