# फ़ार्म स्टोरीज़ इंस्टॉल करें

फ़ार्म स्टोरीज़ मुफ़्त है और कोई खाता नहीं बनाना पड़ता। हर डाउनलोड
[सबसे नए संस्करण](https://github.com/hearthewild/farm-stories/releases/latest) वाले पेज पर है।

!!! info "मेरा कंप्यूटर चेतावनी क्यों देता है?"
    ऐप पर साइन करने के लिए Apple और Microsoft हर साल पैसे लेते हैं। फ़ार्म स्टोरीज़ मुफ़्त है और स्वयंसेवकों ने बनाया है, इसलिए इसके डाउनलोड
    साइन नहीं हैं, और पहली बार आपका कंप्यूटर चेतावनी देता है। नीचे के क़दम उस चेतावनी से आगे जाने का सुरक्षित तरीका हैं।
    पूरा कोड [पढ़ने के लिए खुला है](https://github.com/hearthewild/farm-stories)।

=== "Mac"

    macOS 15 (Sequoia) या नए पर चलता है।

    1. **Farm-Stories-mac.dmg** डाउनलोड करें (Apple silicon वाले Mac, M1 और नए)। पुराने Intel Mac के लिए
       **Farm-Stories-mac-intel.dmg** डाउनलोड करें। पता नहीं आपके पास कौन सा है? Apple मेनू › **About This Mac**: "Chip: Apple" है तो
       Apple silicon, "Processor: Intel" है तो Intel।
    2. इसे खोलें और **Farm Stories** को **Applications** में खींचें।
    3. Applications से फ़ार्म स्टोरीज़ खोलें। macOS कहेगा कि वह ऐप को जाँच नहीं पाया: **Done** दबाएँ ("Move to Bin" नहीं)।
    4. **System Settings › Privacy & Security** खोलें, नीचे फ़ार्म स्टोरीज़ वाली लाइन तक जाएँ और
       **Open Anyway** दबाएँ। पूछे तो अपने Mac का पासवर्ड डालें।
    5. फ़ार्म स्टोरीज़ खुल जाता है। अब से यह आम तरह से खुलेगा।

=== "Windows"

    Windows 10 और 11 पर चलता है।

    1. [**Microsoft Store**](https://apps.microsoft.com/detail/9MWPJ9M0JM8R) से लें और **Get** दबाएँ: बस, और कुछ नहीं करना।
    2. या **Farm-Stories-windows-setup.exe** डाउनलोड करके खोलें। अगर नीले डिब्बे में **"Windows protected your PC"** लिखा आए,
       तो **More info** दबाएँ, फिर **Run anyway**, और इंस्टॉलर के कहे अनुसार चलें।

    अगर ब्राउज़र कहे कि फ़ाइल "isn't commonly downloaded", तो **Keep** चुनें (Edge में: **… › Keep › Keep anyway**)।

=== "Linux"

    ज़्यादातर 64-bit Linux डेस्कटॉप के लिए।

    - **Debian, Ubuntu, Mint, Pop!_OS:** `.deb` डाउनलोड करें, फिर `sudo apt install ./Farm-Stories-linux.deb` चलाएँ।
    - **कोई और Linux:** `.AppImage` डाउनलोड करें, `chmod +x Farm-Stories-linux.AppImage` से इसे चलने लायक बनाएँ,
      फिर खोलें।

=== "Android फ़ोन"

    Android 8 या नए पर चलता है।

    1. फ़ोन पर [सबसे नया संस्करण](https://github.com/hearthewild/farm-stories/releases/latest) खोलें और
       **FarmStories-<version>.apk** डाउनलोड करें।
    2. डाउनलोड हुई फ़ाइल खोलें। Android पूछेगा कि ब्राउज़र से इंस्टॉल की अनुमति दें: **Settings** दबाएँ,
       **Allow from this source** चालू करें, फिर वापस आएँ।
    3. **Install** दबाएँ। अगर Play Protect किसी अनजान ऐप की चेतावनी दे, तो **More details › Install anyway** दबाएँ।

    फिर [इसे अपने कंप्यूटर से जोड़ें](phone.md)।

=== "iPhone"

    डाउनलोड के लिए कोई iPhone ऐप नहीं है: Apple सिर्फ़ अपने App Store के ऐप चलने देता है। इसकी जगह दो मुफ़्त तरीके
    [Installing › iPhone](https://github.com/hearthewild/farm-stories/blob/main/docs/INSTALL.md#iphone) में हैं: अपने
    छोटे server से Safari में अपना खेत खोलें, या Mac पर ऐप ख़ुद बनाएँ।

## अपना खेत शुरू करें

फ़ार्म स्टोरीज़ पहली बार खुलने पर आप:

- Sunbird Hollow में घूमकर देखने के लिए **Try a demo farm** दबा सकते हैं, या
- **Start a new farm…** दबाएँ, उसे नाम दें और उसके लिए एक फ़ोल्डर चुनें। iCloud Drive, Dropbox
  या OneDrive जैसा cloud फ़ोल्डर एक कॉपी सुरक्षित रखता है। नया खेत खाली खुलता है, [नक्शे](../land/map.md) पर अपनी ज़मीन बनाने के लिए तैयार।

!!! tip "अपना खेत सुरक्षित रखें"
    आपका पूरा खेत एक फ़ाइल है (`farm.gpkg`), और उसके बगल में फ़ोटो का एक फ़ोल्डर (`farm.media`)। फ़ार्म स्टोरीज़ अपने
    बैकअप ख़ुद रखता है, फिर भी कभी-कभी दोनों को USB ड्राइव या किसी दूसरे कंप्यूटर पर भी कॉपी करें।

## अपडेट करना

नया संस्करण डाउनलोड करें और पुराने के ऊपर इंस्टॉल करें। आपका खेत बना रहता है, और कुछ भी बदलने से पहले
फ़ार्म स्टोरीज़ उसकी अपनी कॉपी बना लेता है।

<!-- en: 9ab62d60bc7b -->
