import 'package:flutter_test/flutter_test.dart';
import 'package:agentdock/main.dart';

void main() {
  testWidgets('renders empty AgentDock shell', (WidgetTester tester) async {
    await tester.pumpWidget(const AgentDockApp());
    expect(find.text('AGENTDOCK'), findsOneWidget);
  });
}