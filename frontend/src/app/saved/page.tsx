import { redirect } from 'next/navigation';

export default function SavedPage() {
  redirect('/my-career?tab=saved');
}
