export function UnsupportedFilesNote({ count }: { count: number }) {
  return (
    <p className="m-0 mt-3 text-sm text-muted">
      {count === 1
        ? '1 file was skipped because it is not a Google Doc'
        : `${count} files were skipped because they are not Google Docs`}{' '}
      (for example Word files or PDFs). To include a Word file, open it in
      Google Docs and choose File → Save as Google Docs, then sync again.
    </p>
  )
}
