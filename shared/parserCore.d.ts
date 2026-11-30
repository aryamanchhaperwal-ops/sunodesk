import type { ParsedVoiceOperation } from '@/types/domain';

export function normalizeNumerals(input: string): string;
export function resolveDueDate(
  text: string,
  baseDate?: Date
): { dueDate: string | null; dueDateLabel: string | null };
export function extractAmount(text: string): number | null;
export function extractQuantity(text: string): number;
export function parseVoiceTranscriptDeterministic(
  transcript: string,
  context?: {
    customers?: Array<{ name: string }>;
    products?: Array<{ name: string }>;
  }
): ParsedVoiceOperation;
