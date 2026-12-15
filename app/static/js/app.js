// Main entry point - imports all components and exposes them for Alpine.js

// Import managers (shared singletons)
import { serverModeManager } from './managers/serverModeManager.js';

// Import utilities
import { parseTimeString, updateTimeString } from './utils/timeUtils.js';

// Import components
import { configManager } from './components/configManager.js';
import { scheduleConfig } from './components/scheduleConfig.js';
import { sshKeysConfig } from './components/sshKeysConfig.js';
import { userconfConfig } from './components/userconfConfig.js';
import { configUpload } from './components/configUpload.js';
import { resetConfig } from './components/resetConfig.js';
import { networkConfig } from './components/networkConfig.js';
import { radiotrackingConfig } from './components/radiotrackingConfig.js';
import { soundscapepipeConfig } from './components/soundscapepipeConfig.js';
import { tslocationConfig } from './components/tslocationConfig.js';
import { tsupdateConfig } from './components/tsupdateConfig.js';
import { statusPage } from './components/statusPage.js';
import { servicesList } from './components/servicesList.js';
import { geolocationMap } from './components/geolocationMap.js';
import { radiotrackingSummary } from './components/radiotrackingSummary.js';
import { soundscapepipeSummary } from './components/soundscapepipeSummary.js';
import { powerSummary } from './components/powerSummary.js';
import { usbStorage } from './components/usbStorage.js';
import { liveTabs } from './components/liveTabs.js';
import { liveSignalPower } from './components/liveSignalPower.js';
import { liveFrequencyUsage } from './components/liveFrequencyUsage.js';
import { liveSignalDetail } from './components/liveSignalDetail.js';
import { liveDetections } from './components/liveDetections.js';
import { liveInputLevels } from './components/liveInputLevels.js';
import { liveFskSignal } from './components/liveFskSignal.js';
import { liveFskTags } from './components/liveFskTags.js';
import { liveFskReceivers } from './components/liveFskReceivers.js';
import { liveLbPassages } from './components/liveLbPassages.js';
import { liveLbBarriers } from './components/liveLbBarriers.js';
import { liveEnvironment } from './components/liveEnvironment.js';
import { audioStreamPlayer } from './components/audioStreamPlayer.js';
import { logViewer } from './components/logViewer.js';
import { shellViewer } from './components/shellViewer.js';

// Expose components globally for Alpine.js x-data directives
window.configManager = configManager;
window.scheduleConfig = scheduleConfig;
window.sshKeysConfig = sshKeysConfig;
window.userconfConfig = userconfConfig;
window.configUpload = configUpload;
window.resetConfig = resetConfig;
window.networkConfig = networkConfig;
window.radiotrackingConfig = radiotrackingConfig;
window.soundscapepipeConfig = soundscapepipeConfig;
window.tsupdateConfig = tsupdateConfig;
window.tslocationConfig = tslocationConfig;
window.statusPage = statusPage;
window.servicesList = servicesList;
window.geolocationMap = geolocationMap;
window.radiotrackingSummary = radiotrackingSummary;
window.soundscapepipeSummary = soundscapepipeSummary;
window.powerSummary = powerSummary;
window.usbStorage = usbStorage;
window.liveTabs = liveTabs;
window.liveSignalPower = liveSignalPower;
window.liveFrequencyUsage = liveFrequencyUsage;
window.liveSignalDetail = liveSignalDetail;
window.liveDetections = liveDetections;
window.liveInputLevels = liveInputLevels;
window.liveFskSignal = liveFskSignal;
window.liveFskTags = liveFskTags;
window.liveFskReceivers = liveFskReceivers;
window.liveLbPassages = liveLbPassages;
window.liveLbBarriers = liveLbBarriers;
window.liveEnvironment = liveEnvironment;
window.audioStreamPlayer = audioStreamPlayer;
window.logViewer = logViewer;
window.shellViewer = shellViewer;

// Expose what templates use: the server mode manager (config group links in the navbar)
window.serverModeManager = serverModeManager;

// Expose utility functions that may be called from templates
window.parseTimeString = parseTimeString;
window.updateTimeString = updateTimeString;

// Signal that modules are ready for Alpine.js
window.appModulesReady = true;
window.dispatchEvent(new CustomEvent('app-modules-ready'));
