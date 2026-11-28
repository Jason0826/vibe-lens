import 'dup_a.dart';
import 'dup_b.dart';
import 'live.dart';

void main() {
  liveGreeting();
  // 两个克隆体都被调用：它们必须算"活代码"，克隆检测才只报克隆、不报死码
  print(dupWork('main'));
  print(dupWorkToo('main'));
}
