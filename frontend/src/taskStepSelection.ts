export function resetTaskStepAfterSelection(previousTaskId: string | null | undefined, targetTaskId: string, selected: boolean): boolean {
  return selected && previousTaskId !== targetTaskId;
}
