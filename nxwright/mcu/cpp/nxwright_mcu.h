// nxwright's MCU library for C++: the core.
//
// The MCU is the program at the other end of a Nextion screen's serial line.
// The screen knows a page or a component by its ID, a number. This header
// builds the instructions that set and read an attribute of a component
// through its IDs, cuts the bytes that the screen sent into messages, and
// decodes a message.
//
//   uint8_t buffer[64];
//   size_t length = nxwright::mcu::SetText(
//       buffer, sizeof buffer, nxwright::screen::home::title, "txt", "Hello");
//   Serial.write(buffer, length);
//
// `nxwright generate cpp` writes a header with the IDs of a project's pages
// and components, such as nxwright::screen::home::title above. That header
// includes this one.
//
// The core runs on a microcontroller. It compiles as C++11, includes only C
// headers, and does not allocate memory or throw exceptions. Every function
// writes into a buffer that the caller gives, and the caller sends that
// buffer on whatever serial port its board has.
//
// nxwright's Python library, nxwright.mcu, gives the same bytes for the
// same operations.

#ifndef NXWRIGHT_MCU_H_
#define NXWRIGHT_MCU_H_

#include <stddef.h>
#include <stdint.h>

namespace nxwright {

// A page or a component of the screen, as its page's ID and its own ID. A
// page's ID is its place among the project's pages, counted from 0. A
// component's ID is its place among its page's components, counted from 1,
// and a page is its own object 0.
struct ScreenObjectId {
  uint8_t page;
  uint8_t id;
};

constexpr bool operator==(ScreenObjectId left, ScreenObjectId right) {
  return left.page == right.page && left.id == right.id;
}

constexpr bool operator!=(ScreenObjectId left, ScreenObjectId right) {
  return !(left == right);
}

namespace mcu {

// The `text_size` of an object without a text, in a header that
// `nxwright generate cpp --with text-sizes` wrote.
constexpr int32_t kNoText = -1;

// How many FF bytes end each instruction and each message of the screen.
constexpr size_t kEndLength = 3;

namespace internal {

// Writes bytes into a buffer, and counts them. Once the buffer is full, the
// bytes are counted and not written, so that the caller can tell that the
// buffer was too small.
struct Writer {
  uint8_t* buffer;
  size_t size;
  size_t length;

  void Put(uint8_t byte) {
    if (length < size) buffer[length] = byte;
    ++length;
  }

  void PutText(const char* text) {
    for (; *text != '\0'; ++text) Put(static_cast<uint8_t>(*text));
  }

  // Writes `value` in decimal.
  void PutNumber(int32_t value) {
    // The magnitude is worked out as an unsigned number, because the
    // lowest int32_t has no positive form.
    uint32_t magnitude = static_cast<uint32_t>(value);
    if (value < 0) {
      Put('-');
      magnitude = 0u - magnitude;
    }
    uint8_t digits[10];
    size_t count = 0;
    do {
      digits[count++] = static_cast<uint8_t>('0' + magnitude % 10u);
      magnitude /= 10u;
    } while (magnitude != 0u);
    while (count > 0) Put(digits[--count]);
  }

  // Writes an attribute of `object` the way an instruction reaches it by
  // the two IDs, such as p[1].b[5].txt.
  void PutAttribute(ScreenObjectId object, const char* attribute) {
    PutText("p[");
    PutNumber(object.page);
    PutText("].b[");
    PutNumber(object.id);
    PutText("].");
    PutText(attribute);
  }

  // Writes the FF FF FF that ends an instruction. Returns the instruction's
  // length, or 0 if the buffer was too small for it.
  size_t End() {
    for (size_t count = 0; count < kEndLength; ++count) Put(0xFF);
    return length <= size ? length : 0;
  }
};

// How many bytes follow the first byte of a message of a fixed length,
// before its FF FF FF, or -1 for a message that ends at its first
// FF FF FF. The bytes of a message of a fixed length can be FF too, as in
// a number of -1. The messages are a touch (0x65), the page's ID (0x66), a
// touch's place (0x67, and 0x68 while the screen sleeps), and a number
// (0x71).
inline int FixedLength(uint8_t code) {
  switch (code) {
    case 0x65: return 3;
    case 0x66: return 1;
    case 0x67: return 5;
    case 0x68: return 5;
    case 0x71: return 4;
    default: return -1;
  }
}

}  // namespace internal

// Writes into `buffer`, which has room for `size` bytes, the instruction
// that sets the attribute `attribute` of `object` to the number `value`,
// such as p[1].b[5].val=30, with its FF FF FF. Returns the instruction's
// length, or 0 if the buffer is too small.
//
// The attribute's name is not checked. If the component does not have the
// attribute, the screen answers with its own error.
inline size_t SetNumber(uint8_t* buffer, size_t size, ScreenObjectId object,
                        const char* attribute, int32_t value) {
  internal::Writer writer = {buffer, size, 0};
  writer.PutAttribute(object, attribute);
  writer.Put('=');
  writer.PutNumber(value);
  return writer.End();
}

// Writes into `buffer`, which has room for `size` bytes, the instruction
// that sets the attribute `attribute` of `object` to the text `text`, of
// `length` bytes, such as p[1].b[5].txt="Hello", with its FF FF FF. The
// text's bytes are sent in the encoding they are in, which has to be the
// project's. Returns the instruction's length. Returns 0 if the buffer is
// too small, or if the text contains FF FF FF, where the screen would end
// the instruction.
//
// The screen reads three escapes in a quoted text, and this function
// writes them: a backslash before a backslash or a double quote, and \r
// for a carriage return followed by a line feed.
inline size_t SetText(uint8_t* buffer, size_t size, ScreenObjectId object,
                      const char* attribute, const char* text, size_t length) {
  internal::Writer writer = {buffer, size, 0};
  writer.PutAttribute(object, attribute);
  writer.PutText("=\"");
  size_t ff_bytes = 0;  // how many FF bytes end the text read so far
  for (size_t place = 0; place < length; ++place) {
    const uint8_t byte = static_cast<uint8_t>(text[place]);
    ff_bytes = byte == 0xFF ? ff_bytes + 1 : 0;
    if (ff_bytes == kEndLength) return 0;
    if (byte == '\\' || byte == '"') {
      writer.Put('\\');
      writer.Put(byte);
    } else if (byte == '\r' && place + 1 < length && text[place + 1] == '\n') {
      writer.PutText("\\r");
      ++place;
    } else {
      writer.Put(byte);
    }
  }
  writer.Put('"');
  return writer.End();
}

// The same as SetText above, for a text that ends with a zero byte.
inline size_t SetText(uint8_t* buffer, size_t size, ScreenObjectId object,
                      const char* attribute, const char* text) {
  size_t length = 0;
  while (text[length] != '\0') ++length;
  return SetText(buffer, size, object, attribute, text, length);
}

// Writes into `buffer`, which has room for `size` bytes, the instruction
// that reads the attribute `attribute` of `object`, such as
// get p[1].b[5].txt, with its FF FF FF. The screen answers with a number or
// a text (Decode). Returns the instruction's length, or 0 if the buffer is
// too small.
inline size_t Get(uint8_t* buffer, size_t size, ScreenObjectId object,
                  const char* attribute) {
  internal::Writer writer = {buffer, size, 0};
  writer.PutText("get ");
  writer.PutAttribute(object, attribute);
  return writer.End();
}

// Returns the length of the first message in `data`, the `size` bytes that
// the screen sent. The length includes the message's FF FF FF. Returns 0 if
// the message is not complete yet. To cut the bytes into messages, take that many bytes, and
// call the function again on the bytes after them.
inline size_t MessageLength(const uint8_t* data, size_t size) {
  if (size == 0) return 0;
  const int fixed = internal::FixedLength(data[0]);
  if (fixed >= 0) {
    const size_t length = 1 + static_cast<size_t>(fixed) + kEndLength;
    return size >= length ? length : 0;
  }
  size_t ff_bytes = 0;
  for (size_t place = 0; place < size; ++place) {
    ff_bytes = data[place] == 0xFF ? ff_bytes + 1 : 0;
    if (ff_bytes == kEndLength) return place + 1;
  }
  return 0;
}

// What a message of the screen is.
enum class MessageKind : uint8_t {
  kTouch,      // a component was pressed or released, and sends its ID (0x65)
  kPageShown,  // the page that the screen shows, in reply to sendme (0x66)
  kNumber,     // a number, such as the reply to a get of a number (0x71)
  kText,       // a text, such as the reply to a get of a text (0x70)
  kOther,      // any other message
};

// A decoded message. Only the members that its kind uses have a meaning.
struct Message {
  MessageKind kind;
  uint8_t code;           // the message's first byte
  ScreenObjectId object;  // kTouch: the component. kPageShown: the page.
  bool pressed;           // kTouch: true for a press, false for a release
  int32_t number;         // kNumber
  // kText: the text's bytes, in the project's encoding. kOther: the bytes
  // between the first byte and the FF FF FF. They are inside the message
  // that was decoded, and are not copied.
  const uint8_t* data;
  size_t length;
};

// Decodes `message`, the `size` bytes of one message of the screen, with
// its FF FF FF, into `decoded`. Returns false, and leaves `decoded` as it
// was, if the bytes are not exactly one message, of the length that
// MessageLength returns.
inline bool Decode(const uint8_t* message, size_t size, Message* decoded) {
  if (size <= kEndLength || MessageLength(message, size) != size) return false;
  for (size_t place = size - kEndLength; place < size; ++place) {
    if (message[place] != 0xFF) return false;
  }
  const uint8_t* data = message + 1;
  Message found = {MessageKind::kOther, message[0], {0, 0}, false, 0, data,
                   size - 1 - kEndLength};
  switch (found.code) {
    case 0x65:
      found.kind = MessageKind::kTouch;
      found.object.page = data[0];
      found.object.id = data[1];
      found.pressed = data[2] != 0;
      break;
    case 0x66:
      found.kind = MessageKind::kPageShown;
      found.object.page = data[0];
      break;
    case 0x71:
      found.kind = MessageKind::kNumber;
      // The number's four bytes, the lowest first.
      found.number = static_cast<int32_t>(
          static_cast<uint32_t>(data[0]) | static_cast<uint32_t>(data[1]) << 8 |
          static_cast<uint32_t>(data[2]) << 16 | static_cast<uint32_t>(data[3]) << 24);
      break;
    case 0x70:
      found.kind = MessageKind::kText;
      break;
    default:
      break;
  }
  *decoded = found;
  return true;
}

}  // namespace mcu
}  // namespace nxwright

#endif  // NXWRIGHT_MCU_H_
