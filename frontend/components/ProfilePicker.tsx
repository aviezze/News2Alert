import type { Profile } from "@/lib/types";

export function ProfilePicker({ value, onChange }: { value: Profile; onChange: (p: Profile) => void }) {
  return (
    <select aria-label="Risk profile" value={value} onChange={(e) => onChange(e.target.value as Profile)} className="control">
      <option value="conservative">Careful</option><option value="moderate">Moderate</option><option value="aggressive">Takes risks</option>
    </select>
  );
}
