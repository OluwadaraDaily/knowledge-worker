import { FolderPicker } from '../../sources'
import { StepHeading } from '../StepHeading'

export function ChooseSourcesStep({
  onSaved,
}: {
  /** Called with whether anything is now selected. */
  onSaved: (anySelected: boolean) => void
}) {
  return (
    <>
      <StepHeading title="Choose folders and Docs">
        Pick the folders to search. Everything inside a selected folder is
        included.
      </StepHeading>
      <FolderPicker
        saveLabel="Save and continue"
        onSaved={(saved) =>
          onSaved(saved.folders.length > 0 || saved.documents.length > 0)
        }
      />
    </>
  )
}
