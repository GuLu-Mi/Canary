export function ToastHost({ message }: { message: string | null }) {
  if (!message) return null;
  return <div className="app-toast is-visible" role="status">{message}</div>;
}
