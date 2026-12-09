const dateFormatter = new Intl.DateTimeFormat('uk-UA', { day: 'numeric', month: 'long', year: 'numeric' });
const dateTimeFormatter = new Intl.DateTimeFormat('uk-UA', {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
});
const timeFormatter = new Intl.DateTimeFormat('uk-UA', { hour: '2-digit', minute: '2-digit' });
const dayMonthFormatter = new Intl.DateTimeFormat('uk-UA', { day: 'numeric', month: 'long', timeZone: 'UTC' });
const dayMonthYearFormatter = new Intl.DateTimeFormat('uk-UA', {
  day: 'numeric',
  month: 'long',
  year: 'numeric',
  timeZone: 'UTC',
});
const shortDayFormatter = new Intl.DateTimeFormat('uk-UA', { day: 'numeric', month: 'short', timeZone: 'UTC' });
const monthFormatter = new Intl.DateTimeFormat('uk-UA', { month: 'short', timeZone: 'UTC' });
const weekdayFormatter = new Intl.DateTimeFormat('uk-UA', { weekday: 'short', timeZone: 'UTC' });
const longDayFormatter = new Intl.DateTimeFormat('uk-UA', {
  weekday: 'long',
  day: 'numeric',
  month: 'long',
  timeZone: 'UTC',
});
const KYIV_TIME_ZONES = ['Europe/Kyiv', 'Europe/Kiev'];
const DAY_MS = 86400000;
const NEAR_DAYS = 90;

export function formatDate(value: string): string {
  return dateFormatter.format(new Date(value));
}

export function formatDateTime(value: string): string {
  return dateTimeFormatter.format(new Date(value));
}

export function formatSince(value: string): string {
  const date = new Date(value);
  const now = new Date();
  const today =
    date.getFullYear() === now.getFullYear() && date.getMonth() === now.getMonth() && date.getDate() === now.getDate();
  return today ? timeFormatter.format(date) : dateTimeFormatter.format(date);
}

export function capitalize(value: string): string {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

function dayDate(day: string): Date {
  return new Date(`${day}T00:00:00Z`);
}

export function todayInKyiv(): string {
  const now = new Date();
  for (const timeZone of KYIV_TIME_ZONES) {
    try {
      const parts = new Intl.DateTimeFormat('en-US', {
        timeZone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
      }).formatToParts(now);
      const part = (name: string) => parts.find((item) => item.type === name)?.value;
      const year = part('year');
      const month = part('month');
      const day = part('day');
      if (year && month && day) {
        return `${year}-${month}-${day}`;
      }
    } catch {
      continue;
    }
  }
  return new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())).toISOString().slice(0, 10);
}

export function addDays(day: string, count: number): string {
  return new Date(dayDate(day).getTime() + count * DAY_MS).toISOString().slice(0, 10);
}

export function daysBetween(from: string, to: string): number {
  return Math.round((dayDate(to).getTime() - dayDate(from).getTime()) / DAY_MS);
}

export function formatDay(day: string, today: string): string {
  const offset = daysBetween(today, day);
  if (offset === 0) {
    return 'сьогодні';
  }
  if (offset === 1) {
    return 'завтра';
  }
  if (offset === -1) {
    return 'вчора';
  }
  const withoutYear = day.slice(0, 4) === today.slice(0, 4) || Math.abs(offset) <= NEAR_DAYS;
  return (withoutYear ? dayMonthFormatter : dayMonthYearFormatter).format(dayDate(day));
}

export function weekdayIndex(day: string): number {
  return (dayDate(day).getUTCDay() + 6) % 7;
}

export function dayOfMonth(day: string): number {
  return dayDate(day).getUTCDate();
}

export function formatDayShort(day: string): string {
  return shortDayFormatter.format(dayDate(day));
}

export function formatMonthShort(day: string): string {
  return monthFormatter.format(dayDate(day));
}

export function formatWeekday(day: string, today: string): string {
  const offset = daysBetween(today, day);
  if (offset === 0) {
    return 'Сьогодні';
  }
  if (offset === 1) {
    return 'Завтра';
  }
  return capitalize(weekdayFormatter.format(dayDate(day)));
}

export function formatDayLong(day: string): string {
  return capitalize(longDayFormatter.format(dayDate(day)));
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
