// nxwright's test library for C++: a firmware's tests drive the whole app.
//
// `nxwright simulate app --listen 7000` runs the app of a source folder for
// a program that connects to it. A Simulation is that connection. A test
// touches the app's components, lets the app's time pass, and looks at its
// values, and the firmware under test talks to the screen through the
// simulation's serial line:
//
//   nxwright::testing::Simulation app("127.0.0.1:7000");
//   app.Tap(nxwright::screen::home::save);
//   app.Wait(2);
//   if (app.Page() != "settings") { ... }
//
// The app runs on a simulated clock. Its time passes in two places only:
// in Wait, and in a read of the line that waits for bytes. The firmware's
// code runs in the test's own process, when the test calls it, and nothing
// else runs at the same time, so a test goes the same way every time.
//
// This header needs the JSON library nlohmann/json, which your build has to
// provide, as <nlohmann/json.hpp>. The header is for a program on a
// computer, because it uses the C++ standard library, exceptions, and the
// system's sockets.
//
// docs/simulation-protocol.md has the messages that travel on the
// connection.

#ifndef NXWRIGHT_TESTING_H_
#define NXWRIGHT_TESTING_H_

#if defined(__has_include)
#if !__has_include(<nlohmann/json.hpp>)
#error "nxwright_testing.h requires the JSON library nlohmann/json. Install it, or add the \
folder that contains nlohmann/json.hpp to the folders that your compiler searches for headers."
#endif
#endif

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#include <map>
#include <stdexcept>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "nxwright_mcu_pc.h"

namespace nxwright {
namespace testing {

// The version of the protocol that this library uses.
constexpr int kProtocol = 1;

// A call that failed. Either the simulation could not run it, such as a
// touch of a component that the page shown does not have, or the connection
// is lost.
class Error : public std::runtime_error {
 public:
  explicit Error(const std::string& message) : std::runtime_error(message) {}
};

// An error in the app's own code that the simulation cannot carry on from,
// such as a division by zero or a loop that does not end. The app stands
// still where the error happened, and goes on with the test's next call.
class AppCodeError : public Error {
 public:
  AppCodeError(const std::string& message, const std::string& kind, const std::string& file,
               int line, const std::string& event, double time)
      : Error(message), kind(kind), file(file), line(line), event(event), time(time) {}

  std::string kind;   // the name of the error's type, such as "ZeroDivisionError"
  std::string file;   // the file of the source folder where the code stopped
  int line;           // the line in that file, counted from 1, or 0 if unknown
  std::string event;  // the event or the function that contains the line
  double time;        // the app's time when it happened, in seconds
};

namespace internal {

// The connection to a simulation, which carries one call at a time.
class Connection {
 public:
  // Connects to the simulation at `address`, written as host:port, and
  // exchanges the protocol's first messages. Throws Error if it cannot
  // connect, if the simulation uses another version of the protocol, or if
  // the app does not start.
  explicit Connection(const std::string& address) : socket_(mcu::internal::kNoSocket) {
    std::string reason;
    socket_ = mcu::internal::ConnectedTo(address, &reason);
    if (socket_ == mcu::internal::kNoSocket) {
      throw Error("could not connect to the simulation at " + address + ": " + reason);
    }
    // Each call is a small message, and the test waits for its answer. So
    // the system must send each message at once, and not wait for more
    // bytes to send with it.
    const int on = 1;
    setsockopt(socket_, IPPROTO_TCP, TCP_NODELAY, reinterpret_cast<const char*>(&on), sizeof on);
    // A constructor that throws does not run the destructor, so the socket
    // is closed here.
    try {
      SendLine({{"protocol", kProtocol}, {"role", "test"}});
      const nlohmann::json answer = ReceiveLine();
      if (answer.contains("error")) throw Error(Text(answer["error"], "message"));
    } catch (...) {
      Close();
      throw;
    }
  }

  ~Connection() { Close(); }
  Connection(const Connection&) = delete;
  Connection& operator=(const Connection&) = delete;

  // Makes the call `name` with `arguments`, and returns its result. Throws
  // AppCodeError for an error of the app's code, and Error for any other
  // failure.
  nlohmann::json Call(const std::string& name, const nlohmann::json& arguments) {
    const int id = ++calls_;
    SendLine({{"id", id}, {"call", name}, {"arguments", arguments}});
    const nlohmann::json answer = ReceiveLine();
    if (answer.contains("error")) {
      const nlohmann::json& error = answer["error"];
      const std::string message = Text(error, "message");
      if (error.contains("app_code")) {
        const nlohmann::json& code = error["app_code"];
        const nlohmann::json line = code.value("line", nlohmann::json());
        const nlohmann::json time = code.value("time", nlohmann::json());
        throw AppCodeError(message, Text(code, "kind"), Text(code, "file"),
                           line.is_number() ? line.get<int>() : 0, Text(code, "event"),
                           time.is_number() ? time.get<double>() : 0.0);
      }
      throw Error(message);
    }
    if (!answer.contains("id") || answer["id"] != id) {
      throw Error("the simulation answered another call than the one that was made");
    }
    return answer.value("result", nlohmann::json());
  }

 private:
  // The text of `key` in `object`, or an empty text if it has none.
  static std::string Text(const nlohmann::json& object, const char* key) {
    const nlohmann::json value = object.value(key, nlohmann::json());
    return value.is_string() ? value.get<std::string>() : std::string();
  }

  // Sends `message` as one line.
  void SendLine(const nlohmann::json& message) {
    const std::string text = message.dump() + "\n";
    size_t sent = 0;
    while (sent < text.size()) {
      const int count = static_cast<int>(send(socket_, text.data() + sent,
                                              static_cast<int>(text.size() - sent),
                                              mcu::internal::kSendFlags));
      if (count <= 0) {
        Close();
        throw Error("the simulation closed the connection");
      }
      sent += static_cast<size_t>(count);
    }
  }

  // Returns the next message of the simulation, which is one line.
  nlohmann::json ReceiveLine() {
    size_t end = received_.find('\n');
    while (end == std::string::npos) {
      char piece[4096];
      const int count = socket_ == mcu::internal::kNoSocket
                            ? 0
                            : static_cast<int>(recv(socket_, piece, sizeof piece, 0));
      if (count <= 0) {
        Close();
        throw Error("the simulation closed the connection");
      }
      received_.append(piece, static_cast<size_t>(count));
      end = received_.find('\n');
    }
    const std::string text = received_.substr(0, end);
    received_.erase(0, end + 1);
    const nlohmann::json message = nlohmann::json::parse(text, nullptr, false);
    if (!message.is_object()) throw Error("the simulation sent a message that is not JSON");
    return message;
  }

  void Close() {
    if (socket_ != mcu::internal::kNoSocket) mcu::internal::CloseSocket(socket_);
    socket_ = mcu::internal::kNoSocket;
  }

  mcu::internal::Socket socket_;
  std::string received_;  // what came from the simulation and is not a whole line yet
  int calls_ = 0;
};

}  // namespace internal

// The screen's serial line of a Simulation, for the firmware under test. It
// has the same two functions as nxwright::mcu::SimulatorLine, with the same
// meaning. A test gets it from Simulation::line().
class Line {
 public:
  // `connection` is the simulation's own, and has to outlive the line.
  explicit Line(internal::Connection* connection) : connection_(connection) {}
  Line(const Line&) = delete;
  Line& operator=(const Line&) = delete;

  // Sends the `size` bytes of `data` to the screen. Returns true. Where a
  // SimulatorLine returns false, this function throws Error: the test has
  // lost its simulation.
  bool Write(const uint8_t* data, size_t size) {
    static const char kDigits[] = "0123456789abcdef";
    std::string hex;
    hex.reserve(size * 2);
    for (size_t place = 0; place < size; ++place) {
      hex.push_back(kDigits[data[place] >> 4]);
      hex.push_back(kDigits[data[place] & 0x0F]);
    }
    connection_->Call("write", {{"data", hex}});
    return true;
  }

  // Reads the bytes that the screen sent into `buffer`, which has room for
  // `size` bytes, and returns how many. If the screen sent none yet, the
  // app's time passes until it does, for `timeout_milliseconds` at most,
  // and the function returns 0 if none came. With a negative time, it
  // waits for up to most_wait_seconds() of the app's time, and throws Error
  // if no byte came by then.
  int Read(uint8_t* buffer, size_t size, int timeout_milliseconds) {
    if (waiting_.empty()) {
      const double wait = timeout_milliseconds < 0 ? most_wait_seconds_
                                                   : timeout_milliseconds / 1000.0;
      Take(connection_->Call("read", {{"wait", wait}}).value("data", std::string()));
      if (waiting_.empty() && timeout_milliseconds < 0) {
        char seconds[32];
        snprintf(seconds, sizeof seconds, "%g", most_wait_seconds_);
        throw Error(std::string("the screen sent nothing in ") + seconds +
                    " seconds of the app's time, and the read has no time limit. Please give "
                    "the read a time limit.");
      }
    }
    const size_t count = waiting_.size() < size ? waiting_.size() : size;
    for (size_t place = 0; place < count; ++place) buffer[place] = waiting_[place];
    waiting_.erase(waiting_.begin(), waiting_.begin() + static_cast<std::ptrdiff_t>(count));
    return static_cast<int>(count);
  }

  // How long a read with a negative time waits at most, in seconds of the
  // app's time. It is 600 unless a test sets it. Without this limit, a
  // firmware that waits for a byte that never comes would hang its test.
  double most_wait_seconds() const { return most_wait_seconds_; }
  void set_most_wait_seconds(double seconds) { most_wait_seconds_ = seconds; }

 private:
  // Adds the bytes of `hex` to the bytes that wait to be read. The
  // simulation writes each byte as two hexadecimal digits in lower case,
  // with a space between two bytes.
  void Take(const std::string& hex) {
    int high = -1;
    for (const char digit : hex) {
      if (digit == ' ') continue;
      const int value = digit <= '9' ? digit - '0' : digit - 'a' + 10;
      if (high < 0) {
        high = value;
      } else {
        waiting_.push_back(static_cast<uint8_t>(high * 16 + value));
        high = -1;
      }
    }
  }

  internal::Connection* connection_;
  double most_wait_seconds_ = 600;
  std::vector<uint8_t> waiting_;  // the bytes taken from the screen and not read yet
};

// The app of a source folder, running in `nxwright simulate`, for a test.
class Simulation {
 public:
  // Connects to the simulation at `address`, written as host:port, such as
  // "127.0.0.1:7000". The app starts afresh for this connection, and ends
  // when the Simulation is destroyed. Throws Error if it cannot connect, if
  // the simulation uses another version of the protocol, or if the app does
  // not start.
  explicit Simulation(const std::string& address) : connection_(address), line_(&connection_) {}
  Simulation(const Simulation&) = delete;
  Simulation& operator=(const Simulation&) = delete;

  // Touches. A component is given as the entry of a header that
  // `nxwright generate cpp` wrote, or as the name that the code of the page
  // shown uses. It has to be on the page shown.

  // Presses a component, then releases it.
  void Tap(ScreenObjectId component) { Call("tap", Ids(component)); }
  void Tap(const std::string& component) { Call("tap", {{"component", component}}); }
  // Presses a component at its middle, and holds it.
  void Press(ScreenObjectId component) { Call("press", Ids(component)); }
  void Press(const std::string& component) { Call("press", {{"component", component}}); }
  // Ends the touch that is held.
  void Release() { Call("release", nlohmann::json::object()); }
  // Presses the screen at the page's pixel (x, y), and holds it.
  void PressAt(int x, int y) { Call("press_at", {{"x", x}, {"y", y}}); }
  // Moves the touch that is held to the page's pixel (x, y).
  void Move(int x, int y) { Call("move", {{"x", x}, {"y", y}}); }

  // Time, and the world outside the screen.

  // Lets `seconds` seconds of the app's time pass. Its timers run meanwhile.
  void Wait(double seconds) { Call("wait", {{"seconds", seconds}}); }
  // Runs an instruction the way the screen runs one from its serial line,
  // such as "page settings".
  void Send(const std::string& instruction) { Call("send", {{"instruction", instruction}}); }
  // Sets the level, 0 or 1, at a GPIO pin, from 0 to 7.
  void SetInput(int pin, int level) { Call("set_input", {{"pin", pin}, {"level", level}}); }
  // Sets the levels at several GPIO pins at once, by their pin.
  void SetInputs(const std::map<int, int>& levels) {
    nlohmann::json by_pin = nlohmann::json::object();
    for (const auto& each : levels) by_pin[std::to_string(each.first)] = each.second;
    Call("set_inputs", {{"levels", by_pin}});
  }
  // Starts a signal generator with `settings`, in the form of a settings
  // file, and returns its number.
  int StartGenerator(const nlohmann::json& settings) {
    return Call("start_generator", {{"settings", settings}}).get<int>();
  }
  // Stops the signal generator `number`.
  void StopGenerator(int number) { Call("stop_generator", {{"number", number}}); }
  // Starts the app again, the way a reset of the screen does.
  void StartAgain() { Call("start_again", nlohmann::json::object()); }

  // Looks.

  // The name of the page shown, or an empty text before any page shows.
  std::string Page() {
    const nlohmann::json page = Call("page", nlohmann::json::object());
    return page.is_string() ? page.get<std::string>() : std::string();
  }
  // A value, by the name that the code of the page shown uses, such as
  // "t0.txt": a number or a text.
  nlohmann::json Value(const std::string& name) { return Call("value", {{"name", name}}); }
  // Every value, by its name.
  nlohmann::json Values() { return Call("values", nlohmann::json::object()); }
  // The values of `names`. A component's name alone gives each of its
  // attributes.
  nlohmann::json Values(const std::vector<std::string>& names) {
    return Call("values", {{"names", names}});
  }
  // The components of the page shown, the page first, each with its name,
  // type, x, y, w, h, and whether it is shown.
  nlohmann::json Components() { return Call("components", nlohmann::json::object()); }
  // What the screen shows: "text", "page", and, with `picture`, "png", a
  // PNG picture in base64.
  nlohmann::json Screen(bool picture = true) { return Call("screen", {{"picture", picture}}); }
  // The running signal generators.
  nlohmann::json Generators() { return Call("generators", nlohmann::json::object()); }
  // The log's lines after line number `after`.
  nlohmann::json Log(int after = 0) { return Call("log", {{"after", after}}); }

  // The screen's serial line, for the firmware under test.
  Line& line() { return line_; }

 private:
  static nlohmann::json Ids(ScreenObjectId component) {
    return {{"page", component.page}, {"id", component.id}};
  }

  nlohmann::json Call(const std::string& name, const nlohmann::json& arguments) {
    return connection_.Call(name, arguments);
  }

  internal::Connection connection_;  // declared before the line, which uses it
  Line line_;
};

}  // namespace testing
}  // namespace nxwright

#endif  // NXWRIGHT_TESTING_H_
