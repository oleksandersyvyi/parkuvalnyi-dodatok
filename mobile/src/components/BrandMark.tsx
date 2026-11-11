import Svg, { Rect } from 'react-native-svg';

import { colors } from '@/theme';

export function BrandMark({ size = 64 }: { size?: number }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 64 64">
      <Rect x={0} y={0} width={64} height={64} rx={18} fill={colors.accent} />
      <Rect x={13} y={22} width={8} height={28} rx={3} fill={colors.onAccent} />
      <Rect x={17} y={21} width={36} height={7} rx={3.5} fill={colors.onAccent} transform="rotate(-24 17 24.5)" />
      <Rect x={27} y={15.5} width={5} height={7} fill={colors.accent} transform="rotate(-24 17 24.5)" />
      <Rect x={39} y={15.5} width={5} height={7} fill={colors.accent} transform="rotate(-24 17 24.5)" />
      <Rect x={9} y={49} width={46} height={4} rx={2} fill={colors.onAccent} opacity={0.3} />
    </Svg>
  );
}
