import 'package:material_ui/material_ui.dart';

void main() {
  runApp(const AgentDockApp());
}

class AgentDockApp extends StatelessWidget {
  const AgentDockApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'AgentDock',
      debugShowCheckedModeBanner: false,
      theme: ThemeData.light(useMaterial3: true),
      darkTheme: ThemeData.dark(useMaterial3: true),
      home: const Scaffold(
        body: Center(
          child: Text('AGENTDOCK'),
        ),
      ),
    );
  }
}