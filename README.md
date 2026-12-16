# ID3_editor
Python based MP3 tag editor

## v3 (current)
Qt-based GUI (PySide6), in the `id3editor/` package.

```
pip install -r requirements.txt
python main.py [folder]
```

- Edit tags directly in the table (Tab moves to the next cell); edited cells are shown in bold and
  unsaved rows are marked with `*`.
- Global values (genre, album, date, composer, performer, cover) can be applied to every file.
- Double-click a cover (or right-click a selection) to change or remove it. Covers can also be
  copied and pasted (Ctrl+C / Ctrl+V), including images copied from a web browser.
- Right-click > "Rechercher une pochette en ligne…" searches Deezer, iTunes and MusicBrainz
  (Cover Art Archive) at once and shows all results in a single grid.
- Saving writes only the modified files (ID3 v2.3) and renames each one after its title.

## Older versions
- `v2/`: Tkinter GUI, run with `python v2/ID3_editor_GUI.py`.
- `Legacy/ID3_editor_v2.py`: first CLI-based version.
