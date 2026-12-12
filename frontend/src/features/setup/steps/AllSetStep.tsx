import { Link } from '@tanstack/react-router'

import { button } from '../../../shared/ui/styles'
import { StepHeading } from '../StepHeading'

export function AllSetStep({ documentText }: { documentText: string }) {
  return (
    <>
      <StepHeading title="You're all set">
        {`${documentText} indexed and ready. Ask anything about them.`}
      </StepHeading>
      <div>
        <Link to="/ask" className={button('primary', 'lg')}>
          Start asking
        </Link>
      </div>
    </>
  )
}
