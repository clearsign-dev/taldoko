import { Ionicons } from '@expo/vector-icons';
import { useState } from 'react';
import { Linking, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { BrandHeader } from '../components/BrandHeader';
import { useColors } from '../theme';

// Keep this destination independent of the route, clipboard and review state.
const privacyUrl = 'https://clearsign-dev.github.io/clearsign.dev/privacy/';

const checks = [
  ['Recomputes the Safe signing hash', 'The hash is a fingerprint of the fields you would sign. Taldoko calculates it from those fields.'],
  ['Flags dangerous operations', 'Look for DELEGATECALL, changes to Safe settings and supported calls inside other calls.'],
  ['Compares payment lists', 'Supply an independent list and the proposed Safe record. Check token addresses, recipients, order and raw amounts.'],
  ['Shows what it cannot interpret', 'BLIND means the reviewer cannot fully interpret the call. Stop and investigate.'],
];

const boundaries = [
  'Use public examples only. The payment check covers Safe v1.3.0 and later with 1–32 supported ERC-20 transfers. Gas and refund fields must be zero.',
  'Compare the full proposed signing hash on a separate trusted display. Even a matching list can leave a BLIND finding.',
  'A decoded selector does not prove what deployed contract code will do.',
  'The dedicated seL4 signing platform remains an emulated research system, separate from this phone app.',
];

export default function ScopeScreen() {
  const colors = useColors();
  const [linkFailed, setLinkFailed] = useState(false);
  async function openPrivacy() {
    setLinkFailed(false);
    try {
      await Linking.openURL(privacyUrl);
    } catch {
      setLinkFailed(true);
    }
  }

  return (
    <SafeAreaView style={[styles.safe, { backgroundColor: colors.paper }]} edges={['top', 'left', 'right']}>
      <ScrollView contentContainerStyle={styles.scroll}>
        <View style={styles.maxWidth}>
          <BrandHeader />
          <Text style={[styles.title, { color: colors.ink }]}>What this build can establish</Text>
          <Text style={[styles.intro, { color: colors.inkSoft }]}>Taldoko reviews public Safe records on this device. It has no wallet connection, holds no keys and signs nothing.</Text>

          <View style={styles.list}>
            {checks.map(([title, detail]) => (
              <View key={title} style={[styles.row, { backgroundColor: colors.surface, borderColor: colors.line }]}>
                <Ionicons name="checkmark-circle-outline" size={22} color={colors.clear} />
                <View style={styles.copy}>
                  <Text style={[styles.rowTitle, { color: colors.ink }]}>{title}</Text>
                  <Text style={[styles.rowDetail, { color: colors.inkSoft }]}>{detail}</Text>
                </View>
              </View>
            ))}
          </View>

          <Text accessibilityRole="header" style={[styles.sectionTitle, { color: colors.ink }]}>Your data</Text>
          <Text style={[styles.rowDetail, { color: colors.inkSoft }]}>Taldoko checks records on this device. It does not upload them or save a review history. Never paste keys, recovery words or private lists.</Text>
          <Text style={[styles.rowDetail, { color: colors.inkSoft }]}>Paste reads the clipboard when you tap it. Import may download a file and make a temporary copy. Taldoko tries to delete its copy, but a failed or interrupted import can leave one behind.</Text>
          <Text style={[styles.rowDetail, { color: colors.inkSoft }]}>Use Clear on each screen. Clearing cannot erase the original file or guarantee memory erasure. Keyboards, clipboard sync, backups, screenshots and file providers have their own settings.</Text>
          <View style={[styles.policy, { backgroundColor: colors.surface, borderColor: colors.line }]}>
            <Text style={[styles.rowDetail, { color: colors.inkSoft }]}>The link opens a public web page. The site host can see your IP address. The link contains no review data.</Text>
            <Pressable
              // A web Pressable with role="link" has no href, so Enter does nothing.
              accessibilityRole={Platform.OS === 'web' ? 'button' : 'link'}
              accessibilityLabel="Privacy policy"
              accessibilityHint="Opens the public website in your browser"
              onPress={openPrivacy}
              style={styles.link}
            >
              <Text style={[styles.linkText, { color: colors.accent }]}>Privacy policy ↗</Text>
            </Pressable>
            {linkFailed && (
              <View>
                <Text accessibilityRole="alert" style={[styles.rowTitle, { color: colors.warning }]}>Could not open the browser. You can read the policy at</Text>
                <Text selectable style={[styles.rowDetail, { color: colors.ink }]}>{privacyUrl}</Text>
              </View>
            )}
          </View>
          <Text style={[styles.sectionTitle, { color: colors.ink }]}>Boundaries</Text>
          <View style={[styles.boundaryPanel, { backgroundColor: colors.warningMuted, borderColor: colors.warning }]}>
            {boundaries.map((boundary) => (
              <View key={boundary} style={styles.boundaryRow}>
                <View style={[styles.bullet, { backgroundColor: colors.warning }]} />
                <Text style={[styles.boundaryText, { color: colors.ink }]}>{boundary}</Text>
              </View>
            ))}
          </View>

          <Text style={[styles.version, { color: colors.inkFaint }]}>Mobile evaluation build 0.1.8 · Review API v1</Text>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1 },
  scroll: { padding: 16, paddingBottom: 36 },
  maxWidth: { alignSelf: 'center', maxWidth: 760, width: '100%' },
  title: { fontSize: 25, fontWeight: '800', letterSpacing: 0, marginTop: 30 },
  intro: { fontSize: 14.5, lineHeight: 22, marginTop: 8, maxWidth: 620 },
  list: { gap: 9, marginTop: 22 },
  row: { alignItems: 'flex-start', borderRadius: 8, borderWidth: 1, flexDirection: 'row', gap: 12, padding: 15 },
  copy: { flex: 1 },
  rowTitle: { fontSize: 15, fontWeight: '700', letterSpacing: 0 },
  rowDetail: { fontSize: 13, lineHeight: 19, marginTop: 4 },
  sectionTitle: { fontSize: 18, fontWeight: '700', letterSpacing: 0, marginTop: 28 },
  policy: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 15, paddingVertical: 10, marginTop: 12 },
  link: { minHeight: 48, justifyContent: 'center', alignSelf: 'flex-start', maxWidth: '100%' },
  linkText: { fontSize: 16, fontWeight: '600', textDecorationLine: 'underline' },
  boundaryPanel: { borderLeftWidth: 4, borderRadius: 8, borderWidth: 1, gap: 12, marginTop: 10, padding: 15 },
  boundaryRow: { alignItems: 'flex-start', flexDirection: 'row', gap: 9 },
  bullet: { borderRadius: 3, height: 6, marginTop: 7, width: 6 },
  boundaryText: { flex: 1, fontSize: 13.5, lineHeight: 20 },
  version: { fontSize: 11.5, marginTop: 24, textAlign: 'center' },
});
