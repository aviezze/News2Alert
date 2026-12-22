import { render } from "@testing-library/react";
import { Move } from "@/components/Move";

test("a move that rounds to zero has no arrow and no colour", () => {
  const { container } = render(<Move pct={0.004} />);
  expect(container.querySelector("svg")).toBeNull();
  expect(container.textContent).toBe("0.00%");
});
test("a fall has an arrow and a minus", () => {
  const { container } = render(<Move pct={-1.2} />);
  expect(container.querySelector("svg")).not.toBeNull();
  expect(container.textContent).toBe("\u22121.20%");
});
