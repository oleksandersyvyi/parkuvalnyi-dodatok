const dateFormatter = new Intl.DateTimeFormat('uk-UA', { day: 'numeric', month: 'long', year: 'numeric' });
const dateTimeFormatter = new Intl.DateTimeFormat('uk-UA', {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
});

export function formatDate(value: string): string {
  return dateFormatter.format(new Date(value));
}

export function formatDateTime(value: string): string {
  return dateTimeFormatter.format(new Date(value));
}

export function formatPhone(phone: string): string {
  const match = /^\+380(\d{2})(\d{3})(\d{2})(\d{2})$/.exec(phone);
  if (!match) {
    return phone;
  }
  return `+380 ${match[1]} ${match[2]} ${match[3]} ${match[4]}`;
}

export function formatPlate(plate: string): string {
  const match = /^([A-Z]{2})(\d{4})([A-Z]{2})$/.exec(plate);
  if (!match) {
    return plate;
  }
  return `${match[1]} ${match[2]} ${match[3]}`;
}

export function formatPrice(cents: number, currency: string): string {
  const amount = cents / 100;
  const suffix = currency === 'UAH' ? '₴' : currency;
  return `${amount.toLocaleString('uk-UA', { maximumFractionDigits: 2 })} ${suffix}`;
}

export function initials(firstName: string, lastName: string): string {
  return `${firstName.charAt(0)}${lastName.charAt(0)}`.toUpperCase();
}
