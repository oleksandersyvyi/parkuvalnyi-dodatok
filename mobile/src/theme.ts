export const colors = {
  background: '#0A0A0B',
  surface: '#141416',
  surfaceRaised: '#1C1C1F',
  border: '#26262A',
  text: '#F5F5F7',
  textMuted: '#8E8E93',
  textFaint: '#56565C',
  accent: '#FFA51F',
  accentDeep: '#F0750F',
  accentSoft: 'rgba(255, 165, 31, 0.14)',
  onAccent: '#1A1206',
  success: '#34D399',
  successSoft: 'rgba(52, 211, 153, 0.14)',
  danger: '#FF5A4E',
  dangerSoft: 'rgba(255, 90, 78, 0.14)',
  plate: '#F2F2EE',
  plateText: '#111114',
  plateBand: '#1F4FD8',
} as const;

export const radius = {
  sm: 10,
  md: 14,
  lg: 20,
  xl: 28,
  pill: 999,
} as const;

export const space = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  xxl: 32,
} as const;

export const type = {
  hero: { fontSize: 34, fontWeight: '700', letterSpacing: -0.6 },
  title: { fontSize: 22, fontWeight: '700', letterSpacing: -0.3 },
  heading: { fontSize: 17, fontWeight: '600' },
  body: { fontSize: 16, fontWeight: '400' },
  label: { fontSize: 13, fontWeight: '600', letterSpacing: 0.6, textTransform: 'uppercase' },
  caption: { fontSize: 13, fontWeight: '400' },
} as const;
