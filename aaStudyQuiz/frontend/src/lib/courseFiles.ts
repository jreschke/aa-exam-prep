export function isCourseFile(name: string) {
  return !/^(~\$|\._)/.test(name) && /\.(pdf|docx)$/i.test(name);
}

type Directory = { name: string; values(): AsyncIterable<Directory | FileSystemFileHandle> };
type Picker = Window & { showDirectoryPicker?: (options: { mode: "read" }) => Promise<Directory> };

async function walk(handle: Directory, files: File[]) {
  for await (const item of handle.values()) {
    if ("getFile" in item) {
      if (isCourseFile(item.name)) files.push(await item.getFile());
    } else await walk(item, files);
  }
}

export async function chooseDirectory() {
  const browser = window as Picker;
  if (!browser.showDirectoryPicker) return null;
  const directory = await browser.showDirectoryPicker({mode: "read"});
  const files: File[] = [];
  await walk(directory, files);
  return { files, name: directory.name };
}

// Finder drops use the entries API. Directories can arrive in multiple batches.
async function collect(entry: FileSystemEntry, files: File[]) {
  if (entry.isFile) {
    if (isCourseFile(entry.name)) {
      files.push(await new Promise<File>((ok, fail) => (entry as FileSystemFileEntry).file(ok, fail)));
    }
    return;
  }
  const reader = (entry as FileSystemDirectoryEntry).createReader();
  for (;;) {
    const batch = await new Promise<FileSystemEntry[]>((ok, fail) => reader.readEntries(ok, fail));
    if (!batch.length) return;
    for (const child of batch) await collect(child, files);
  }
}

export async function droppedFiles(transfer: DataTransfer) {
  const entries = Array.from(transfer.items ?? []).map(item => item.webkitGetAsEntry?.()).filter(
    (entry): entry is FileSystemEntry => !!entry
  );
  if (!entries.length) return { files: Array.from(transfer.files), name: "" };
  const files: File[] = [];
  for (const entry of entries) await collect(entry, files);
  return { files, name: entries.length === 1 && entries[0].isDirectory ? entries[0].name : "" };
}
