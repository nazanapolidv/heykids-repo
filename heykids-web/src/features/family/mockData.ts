export interface MockSecondaryTutor {
  relationshipId: string;
  childId: string;
  email: string;
}

export const MOCK_SECONDARY_TUTORS: MockSecondaryTutor[] = [
  { relationshipId: 'rel-sec-1', childId: 'child-1', email: 'abuela@example.com' },
];
