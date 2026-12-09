import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { ApiError } from '@/api/client';
import { api } from '@/api/endpoints';
import type { GuestPass, GuestPassState } from '@/api/types';
import { Screen } from '@/components/Screen';
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Plate,
  SectionTitle,
  StatusText,
  TextButton,
  TextField,
  type StatusTone,
} from '@/components/ui';
import { confirmAction } from '@/confirm';
import {
  addDays,
  capitalize,
  dayOfMonth,
  daysBetween,
  formatDay,
  formatDayLong,
  formatDayShort,
  formatMonthShort,
  formatPlate,
  formatWeekday,
  todayInKyiv,
  weekdayIndex,
} from '@/format';
import { errorMessage, guestEntryLabel, guestPassStateLabels } from '@/messages';
import { colors, radius, space, type } from '@/theme';

const QUICK_DAYS = 7;
const MAX_DAYS_AHEAD = 30;
const ARCHIVE_LIMIT = 20;
const PLATE_ERROR_CODES = new Set(['plate_registered', 'validation_error']);
const WEEKDAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Нд'];

const stateTone: Record<GuestPassState, StatusTone> = {
  active: 'success',
  upcoming: 'accent',
  expired: 'muted',
  cancelled: 'muted',
};

function isCurrent(pass: GuestPass): boolean {
  return pass.state === 'active' || pass.state === 'upcoming';
}

function calendarWeeks(today: string): (string | null)[][] {
  const days = Array.from({ length: MAX_DAYS_AHEAD + 1 }, (_, index) => addDays(today, index));
  const cells: (string | null)[] = [...Array.from({ length: weekdayIndex(today) }, () => null), ...days];
  while (cells.length % 7 !== 0) {
    cells.push(null);
  }
  return Array.from({ length: cells.length / 7 }, (_, row) => cells.slice(row * 7, row * 7 + 7));
}

function Calendar({ today, value, onSelect }: { today: string; value: string; onSelect: (day: string) => void }) {
  return (
    <View style={styles.calendar}>
      <View style={styles.calendarRow}>
        {WEEKDAYS.map((label) => (
          <Text key={label} style={styles.calendarWeekday}>
            {label}
          </Text>
        ))}
      </View>
      {calendarWeeks(today).map((week, row) => (
        <View key={row} style={styles.calendarRow}>
          {week.map((day, column) => {
            if (!day) {
              return <View key={`empty-${column}`} style={styles.calendarCell} />;
            }
            const active = day === value;
            const showMonth = day === today || dayOfMonth(day) === 1;
            return (
              <Pressable
                key={day}
                accessibilityRole="button"
                accessibilityLabel={formatDayLong(day)}
                accessibilityState={{ selected: active }}
                onPress={() => onSelect(day)}
                style={({ pressed }) => [
                  styles.calendarCell,
                  styles.calendarDay,
                  day === today && styles.calendarToday,
                  active && styles.calendarDayActive,
                  pressed && !active && styles.calendarDayPressed,
                ]}
              >
                <Text style={[styles.calendarDayText, active && styles.calendarTextActive]}>{dayOfMonth(day)}</Text>
                {showMonth ? (
                  <Text style={[styles.calendarMonth, active && styles.calendarTextActive]}>{formatMonthShort(day)}</Text>
                ) : null}
              </Pressable>
            );
          })}
        </View>
      ))}
    </View>
  );
}

function PassRow({
  pass,
  today,
  last,
  cancelling,
  onCancel,
}: {
  pass: GuestPass;
  today: string;
  last: boolean;
  cancelling?: boolean;
  onCancel?: () => void;
}) {
  const plate = formatPlate(pass.plate_number);
  const meta = [capitalize(formatDay(pass.valid_on, today)), pass.guest_name].filter(Boolean).join(' · ');
  return (
    <View style={[styles.passRow, !last && styles.divider]}>
      <View style={styles.passInfo}>
        <View style={styles.passHead}>
          <Plate plate={plate} />
          <StatusText label={guestPassStateLabels[pass.state]} tone={stateTone[pass.state]} />
        </View>
        <Text style={styles.passMeta} numberOfLines={1}>
          {meta}
        </Text>
      </View>
      {onCancel ? (
        <TextButton
          label="Анулювати"
          accessibilityLabel={`Анулювати перепустку ${plate}`}
          tone="danger"
          loading={cancelling}
          onPress={onCancel}
        />
      ) : null}
    </View>
  );
}

export default function GuestsScreen() {
  const [passes, setPasses] = useState<GuestPass[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [today, setToday] = useState(todayInKyiv);
  const [plate, setPlate] = useState('');
  const [name, setName] = useState('');
  const [validOn, setValidOn] = useState(today);
  const [calendarOpen, setCalendarOpen] = useState(false);
  const [plateError, setPlateError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [cancellingId, setCancellingId] = useState<string | null>(null);

  const load = useCallback(async () => {
    const currentDay = todayInKyiv();
    setToday(currentDay);
    setValidOn((current) => (current < currentDay ? currentDay : current));
    try {
      setPasses(await api.guestPasses());
      setLoadError(null);
    } catch (error) {
      setLoadError(errorMessage(error));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const pickDay = (day: string) => {
    setValidOn(day);
    setCalendarOpen(false);
    setFormError(null);
  };

  const cancel = async (pass: GuestPass) => {
    const confirmed = await confirmAction(
      'Анулювати перепустку?',
      `${guestEntryLabel(pass.plate_number)} не зможе заїхати ${formatDay(pass.valid_on, today)}`,
      'Анулювати',
    );
    if (!confirmed) {
      return;
    }
    setCancellingId(pass.id);
    try {
      await api.cancelGuestPass(pass.id);
      await load();
    } catch (error) {
      if (error instanceof ApiError && error.code === 'guest_pass_not_found') {
        await load();
      }
      setLoadError(errorMessage(error));
    } finally {
      setCancellingId(null);
    }
  };

  const add = async () => {
    const plateValue = plate.trim();
    const nameValue = name.trim();
    setFormError(null);
    if (!plateValue) {
      setPlateError('Введіть номер авто');
      return;
    }
    setPlateError(null);
    setSaving(true);
    try {
      await api.addGuestPass({ plate_number: plateValue, guest_name: nameValue || null, valid_on: validOn });
      setPlate('');
      setName('');
      setCalendarOpen(false);
      await load();
    } catch (error) {
      if (error instanceof ApiError && PLATE_ERROR_CODES.has(error.code)) {
        setPlateError(
          error.code === 'validation_error'
            ? 'Невірний формат номера, наприклад AA 1234 BC'
            : errorMessage(error),
        );
      } else {
        setFormError(errorMessage(error));
      }
    } finally {
      setSaving(false);
    }
  };

  const current = (passes ?? [])
    .filter(isCurrent)
    .sort((left, right) => left.valid_on.localeCompare(right.valid_on) || left.created_at.localeCompare(right.created_at));
  const archive = (passes ?? []).filter((pass) => !isCurrent(pass)).slice(0, ARCHIVE_LIMIT);
  const quickDays = Array.from({ length: QUICK_DAYS }, (_, index) => addDays(today, index));
  const beyondQuick = daysBetween(today, validOn) >= QUICK_DAYS;

  return (
    <Screen title="Гості" back>
      <ScrollView
        style={styles.flex}
        contentContainerStyle={styles.content}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="interactive"
        automaticallyAdjustKeyboardInsets
        showsVerticalScrollIndicator={false}
      >
        {loadError ? <ErrorBanner message={loadError} /> : null}

        {passes === null && !loadError ? <ActivityIndicator color={colors.accent} style={styles.loader} /> : null}

        {passes !== null && current.length === 0 ? (
          <EmptyState
            title="Гостей поки не заплановано"
            text="Вкажіть номер авто гостя і день, коли він приїде. Камера пропустить його сама."
          />
        ) : null}

        {current.length > 0 ? (
          <Card>
            {current.map((pass, index) => (
              <PassRow
                key={pass.id}
                pass={pass}
                today={today}
                last={index === current.length - 1}
                cancelling={cancellingId === pass.id}
                onCancel={() => void cancel(pass)}
              />
            ))}
          </Card>
        ) : null}

        <SectionTitle>Нова перепустка</SectionTitle>
        <Card style={styles.form}>
          <TextField
            label="Номер авто"
            value={plate}
            onChangeText={(value) => {
              setPlate(value);
              setPlateError(null);
            }}
            autoCapitalize="characters"
            autoCorrect={false}
            autoComplete="off"
            placeholder="AA 1234 BC"
            maxLength={16}
            returnKeyType="next"
            error={plateError}
          />
          <TextField
            label="Ім’я гостя"
            value={name}
            onChangeText={setName}
            autoCapitalize="words"
            autoCorrect={false}
            placeholder="Необов’язково"
            maxLength={100}
            returnKeyType="done"
          />
          <View style={styles.dateField}>
            <Text style={styles.fieldLabel}>Дата</Text>
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              keyboardShouldPersistTaps="handled"
              contentContainerStyle={styles.days}
            >
              {quickDays.map((day) => {
                const active = day === validOn;
                return (
                  <Pressable
                    key={day}
                    accessibilityRole="button"
                    accessibilityLabel={formatDayLong(day)}
                    accessibilityState={{ selected: active }}
                    onPress={() => pickDay(day)}
                    style={({ pressed }) => [styles.day, active && styles.dayActive, pressed && styles.dayPressed]}
                  >
                    <Text style={[styles.dayWeek, active && styles.dayWeekActive]}>{formatWeekday(day, today)}</Text>
                    <Text style={styles.dayDate}>{formatDayShort(day)}</Text>
                  </Pressable>
                );
              })}
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Обрати іншу дату"
                accessibilityState={{ expanded: calendarOpen, selected: beyondQuick }}
                onPress={() => setCalendarOpen((open) => !open)}
                style={({ pressed }) => [
                  styles.day,
                  (calendarOpen || beyondQuick) && styles.dayActive,
                  pressed && styles.dayPressed,
                ]}
              >
                <Text style={[styles.dayWeek, (calendarOpen || beyondQuick) && styles.dayWeekActive]}>
                  {beyondQuick ? formatWeekday(validOn, today) : 'Інша'}
                </Text>
                <Text style={styles.dayDate}>{beyondQuick ? formatDayShort(validOn) : 'дата'}</Text>
              </Pressable>
            </ScrollView>
            {calendarOpen ? <Calendar today={today} value={validOn} onSelect={pickDay} /> : null}
            <Text style={styles.dateHint}>Камера відкриє ворота для гостя {formatDay(validOn, today)}</Text>
          </View>
          {formError ? <ErrorBanner message={formError} /> : null}
          <Button label="Створити перепустку" onPress={() => void add()} loading={saving} />
        </Card>

        {archive.length > 0 ? (
          <>
            <SectionTitle>Архів</SectionTitle>
            <Card>
              {archive.map((pass, index) => (
                <PassRow key={pass.id} pass={pass} today={today} last={index === archive.length - 1} />
              ))}
            </Card>
          </>
        ) : null}
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  flex: {
    flex: 1,
  },
  content: {
    paddingHorizontal: space.lg,
    paddingTop: space.sm,
    paddingBottom: space.xxl,
    gap: space.md,
  },
  loader: {
    marginVertical: space.xxl,
  },
  passRow: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
    gap: space.md,
  },
  divider: {
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  passInfo: {
    flex: 1,
    gap: space.sm,
  },
  passHead: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    flexWrap: 'wrap',
  },
  passMeta: {
    ...type.caption,
    color: colors.textMuted,
  },
  form: {
    padding: space.lg,
    gap: space.lg,
  },
  dateField: {
    gap: space.sm,
  },
  fieldLabel: {
    ...type.label,
    color: colors.textMuted,
  },
  days: {
    gap: space.sm,
  },
  day: {
    minWidth: 68,
    height: 54,
    paddingHorizontal: space.md,
    borderRadius: radius.sm,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 2,
  },
  dayActive: {
    borderColor: colors.accent,
  },
  dayPressed: {
    opacity: 0.8,
  },
  dayWeek: {
    fontSize: 12,
    fontWeight: '600',
    color: colors.textMuted,
  },
  dayWeekActive: {
    color: colors.accent,
  },
  dayDate: {
    fontSize: 15,
    fontWeight: '600',
    color: colors.text,
  },
  dateHint: {
    ...type.caption,
    color: colors.textMuted,
  },
  calendar: {
    paddingVertical: space.sm,
    gap: 2,
  },
  calendarRow: {
    flexDirection: 'row',
  },
  calendarWeekday: {
    flex: 1,
    textAlign: 'center',
    fontSize: 12,
    fontWeight: '600',
    color: colors.textMuted,
    paddingBottom: space.xs,
  },
  calendarCell: {
    flex: 1,
    height: 44,
    alignItems: 'center',
    justifyContent: 'center',
  },
  calendarDay: {
    borderRadius: radius.sm,
  },
  calendarToday: {
    borderWidth: 1,
    borderColor: colors.border,
  },
  calendarDayActive: {
    backgroundColor: colors.accent,
    borderColor: colors.accent,
  },
  calendarDayPressed: {
    backgroundColor: colors.surfaceRaised,
  },
  calendarDayText: {
    fontSize: 15,
    fontWeight: '600',
    color: colors.text,
    fontVariant: ['tabular-nums'],
  },
  calendarMonth: {
    fontSize: 10,
    fontWeight: '600',
    color: colors.textMuted,
  },
  calendarTextActive: {
    color: colors.onAccent,
  },
});
