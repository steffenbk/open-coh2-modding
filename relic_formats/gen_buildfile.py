"""Generate Archive.exe buildfile from extracted attrib folder."""
import os

root = r"c:\tmp\attrib_full"
out = r"c:\tmp\merged_attrib.archivebuild"

files = []
for dirpath, dirnames, filenames in os.walk(root):
    dirnames.sort()
    for fn in sorted(filenames):
        full = os.path.join(dirpath, fn)
        rel = os.path.relpath(full, root)
        files.append(rel)

with open(out, "w") as f:
    f.write('Archive name="HaGoMerged_attrib" blocksize="262144"\n')
    f.write('TOCStart name="attribdata" alias="attrib" path="" relativeroot=""\n')
    f.write('FileSettingsStart defverification="sha1_blocks" defcompression="buffer_compress"\n')
    f.write('FileSettingsEnd\n')
    for path in files:
        f.write(path + "\n")
    f.write("TOCEnd\n")

print(f"Buildfile: {out}")
print(f"Files listed: {len(files)}")
