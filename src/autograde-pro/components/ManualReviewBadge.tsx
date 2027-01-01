import React from 'react';
import { ChaoxingAssignment } from '../types';

export const needsReview = (assignment: ChaoxingAssignment) =>
  assignment.has_attachment_manual_review || (assignment.manual_review_count ?? 0) > 0;

export const ManualReviewBadge: React.FC<{ count?: number | null }> = ({ count }) => (
  <span className="inline-flex mt-1 rounded-md border border-amber-300 bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-900">
    含附件需人工核验{count && count > 0 ? ` (${count})` : ''}
  </span>
);
