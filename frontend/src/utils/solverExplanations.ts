export type ExplanationMode = 'technical' | 'simplified'

export type UserFacingExplanation = {
  summary: string
  why: string
  whatToChange: string
}

export const buildUserFacingSolverError = (technicalMessage: string): UserFacingExplanation => {
  const raw = String(technicalMessage || '').trim()
  const normalized = raw.toLowerCase()

  if (!raw) {
    return {
      summary: 'The solver could not finish this scheduling request.',
      why: 'The run ended before a valid schedule could be produced.',
      whatToChange: 'Try again after checking offerings, rooms, timeslots, and professor assignments for this term.',
    }
  }

  if (normalized.includes('no course offerings found')) {
    return {
      summary: 'No offerings are available for the selected term and scope.',
      why: 'The solver only works on course offerings that exist for the selected school year, semester, and scope.',
      whatToChange: 'Add or import offerings for this term, or select a scope that already has offerings.',
    }
  }

  if (normalized.includes('no professors found')) {
    return {
      summary: 'There are no professors available for assignment.',
      why: 'At least one professor record is required before scheduling can start.',
      whatToChange: 'Create or import professor records, then run the solver again.',
    }
  }

  if (normalized.includes('locked to a professor but professor is not assigned')) {
    return {
      summary: 'A locked offering has no assigned professor.',
      why: 'That offering is marked as professor-locked, but the professor field is empty.',
      whatToChange: 'Assign a professor to the locked offering or unlock the offering before running the solver.',
    }
  }

  if (normalized.includes('no eligible professors found')) {
    return {
      summary: 'An offering has no valid eligible professor.',
      why: 'The offering references eligible professors, but none can be matched or used.',
      whatToChange: 'Update Eligible Professors for that offering, or ensure those professors exist and are active.',
    }
  }

  if (normalized.includes('missing rooms or available timeslots')) {
    return {
      summary: 'Required room or timeslot data is missing.',
      why: 'The solver needs both rooms and unblocked timeslots to construct a schedule.',
      whatToChange: 'Add rooms and unblocked timeslots, then run again.',
    }
  }

  if (normalized.includes('infeasible') || normalized.includes('no feasible') || normalized.includes('not solved')) {
    return {
      summary: 'Current constraints cannot all be satisfied together.',
      why: 'The solver found conflicting requirements for the selected data and constraints.',
      whatToChange: 'Relax strict constraints, add more rooms or timeslots, or adjust offerings and professor availability.',
    }
  }

  if (normalized.includes('timeout') || normalized.includes('time limit')) {
    return {
      summary: 'The solver reached the time limit before finishing.',
      why: 'This run is too large or too constrained to complete within the configured seconds.',
      whatToChange: 'Increase the time limit, reduce scheduling scope, or simplify constraints.',
    }
  }

  return {
    summary: 'The solver returned an internal scheduling error.',
    why: 'A technical condition blocked schedule generation for this run.',
    whatToChange: 'Review data completeness first. If the data looks valid, inspect the technical message and solver logs.',
  }
}

export const buildUserFacingViolation = (
  ruleCode: string,
  constraintType: string,
  technicalDetails: string,
): UserFacingExplanation => {
  const code = String(ruleCode || '').trim().toUpperCase()
  const details = String(technicalDetails || '').trim()

  switch (code) {
    case 'HC2':
      return {
        summary: 'Professor time conflict',
        why: 'A professor is assigned to overlapping class times.',
        whatToChange: 'Move one class to a non-overlapping timeslot or assign a different professor.',
      }
    case 'HC4':
      return {
        summary: 'Room capacity exceeded',
        why: 'The assigned room cannot hold the class size.',
        whatToChange: 'Assign a larger room or reduce enrolled count by section split.',
      }
    case 'HC6':
      return {
        summary: 'Duration does not match grid',
        why: 'Class duration does not align with configured timeslot durations.',
        whatToChange: 'Use a valid timeslot block that matches the required meeting duration.',
      }
    case 'HC7':
    case 'HC8':
    case 'HC9':
    case 'HC20':
      return {
        summary: 'Consecutive class rule violated',
        why: 'Back-to-back meeting combinations break a hard consecutive scheduling rule.',
        whatToChange: 'Separate adjacent meetings by adding a gap or moving one meeting to another day or time.',
      }
    case 'HC10':
      return {
        summary: 'Professor mastery mismatch',
        why: "Assigned professor is not in the offering's eligible or mastery list.",
        whatToChange: "Assign an eligible professor or update the offering's eligible professor list.",
      }
    case 'HC13':
      return {
        summary: 'Professor timeslot restriction violated',
        why: 'The class is placed in a forbidden slot or outside required fixed availability.',
        whatToChange: 'Move the class to an allowed slot or update professor timeslot constraints.',
      }
    case 'HC15':
      return {
        summary: 'Offering lock mismatch',
        why: 'Assigned room or timeslot does not match offering-level lock settings.',
        whatToChange: 'Use the locked room or timeslot for the offering, or update lock settings.',
      }
    case 'HC16':
      return {
        summary: 'Course timeslot requirement not met',
        why: 'The class is not placed in a required or allowed timeslot for its meeting type.',
        whatToChange: 'Move to one of the course allowed timeslots, or update course-timeslot configuration.',
      }
    case 'HC17':
      return {
        summary: 'Lecture meeting pattern mismatch',
        why: 'The scheduled lecture day pattern does not match the allowed lecture pattern.',
        whatToChange: 'Use one of the allowed lecture day combinations for that offering.',
      }
    case 'SC1':
      return {
        summary: 'Outside preferred professor slot',
        why: "The class is outside the professor's preferred timeslots.",
        whatToChange: 'Move this class to a preferred slot where possible.',
      }
    case 'SC3':
      return {
        summary: 'Outside custodian working hours',
        why: 'Room use extends beyond assigned custodian availability window.',
        whatToChange: 'Move the class within custodian work hours or adjust custodian assignment or hours.',
      }
    case 'SC4':
      return {
        summary: 'Late class preference violated',
        why: 'A lower-year class is scheduled later than the preferred cutoff.',
        whatToChange: 'Move the class earlier in the day when possible.',
      }
    case 'SC5':
      return {
        summary: 'Long gap in professor schedule',
        why: 'A professor has an avoidable long idle gap between classes.',
        whatToChange: 'Compact classes to reduce long idle gaps.',
      }
    case 'SC6':
      return {
        summary: 'Teaching days spread is suboptimal',
        why: 'Professor teaching days are too spread out or non-consecutive.',
        whatToChange: 'Cluster classes into fewer, more consecutive teaching days.',
      }
    default:
      return {
        summary: code ? `${code} violation` : 'Scheduling violation',
        why: details || 'The schedule entry violates a configured scheduling rule.',
        whatToChange:
          String(constraintType || '').trim().toLowerCase() === 'hard'
            ? 'Adjust assignment data such as room, timeslot, professor, or offering constraints so this hard rule is satisfied.'
            : 'Adjust the schedule to better match preference rules where possible.',
      }
  }
}
