import { button } from '../../../shared/ui/styles'
import { GOOGLE_START_URL } from '../../connection'
import { StepHeading } from '../StepHeading'
import { TryDemo } from './TryDemo'

export function ConnectStep() {
  return (
    <>
      <StepHeading title="Connect your Google account">
        Knowledge Worker reads the Google Docs in folders you choose, with
        read-only access. Nothing is changed in your Drive.
      </StepHeading>
      <div>
        <a href={GOOGLE_START_URL} className={button('primary', 'lg')}>
          Connect Google
        </a>
      </div>
      <TryDemo />
    </>
  )
}
