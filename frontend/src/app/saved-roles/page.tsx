import { redirect } from 'next/navigation';

export default function SavedRolesRedirectPage() {
  redirect('/my-career?tab=saved');
}
